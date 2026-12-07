package dev.hyperglass.lsposed;
import android.content.Context;
import android.database.ContentObserver;
import android.database.Cursor;
import android.net.Uri;
import android.graphics.Rect;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Log;
import io.github.libxposed.api.XposedInterface;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import java.util.WeakHashMap;
/* Home-screen wallpaper parallax. WindowManager already positions and scales
 * the wallpaper surface through WindowState.setWallpaperOffset; the tilt is
 * folded into those arguments, so every wallpaper engine moves the same way
 * and the launcher's SurfaceFlinger backdrop samples the shifted wallpaper. */
final class WallpaperTilt implements SensorEventListener {
 private static final String TAG="HyperGlass";
 private static final String HOME="com.miui.home";
 static final Uri SETTINGS=Uri.parse("content://dev.hyperglass.lsposed.tilt/settings");
 static final float[] SHIFTS={0.015f,0.025f,0.035f}; // peak shift per level, fraction of the shorter side
 private static final float OVERSCAN=1.1f;    // scale margin over the peak shift
 private static final float RANGE=0.35f;      // rotation (rad) that reaches the peak
 private static final float RECENTER=2f;      // reference attitude follow time (s)
 private static final float FOLLOW=0.08f;     // output smoothing (s)
 private static final float FADE=0.25f;       // enter / leave home, catch-up after a freeze (s)
 private static final long CATCH_UP_NS=400_000_000L;
 private static final long IDLE_NS=1_000_000_000L;
 private static final int PERIOD_US=16_667;
 private final XposedInterface xposed;
 private final Field target,service,tokens,display,isWallpaper,globalLock,context;
 private final Method owner,parentFrame,tokenUpdate,rotation,displayId,windowDisplay,keyguardLocked;
 private Method inTransition;private Field transitions;
 private final Field lastHScale,lastVScale,lastPosition;private final Method updateScale,schedule;
 private final Set<Object> windows=Collections.newSetFromMap(new WeakHashMap<>());
 private Object miuiAnimation;private Method miuiAnimating;private boolean pendingRefresh,wasMoving;private long frozenUntil;
 private volatile Object controller;
 private volatile float outX,outY,over=1f; // over: share of the overscan in effect
 private volatile boolean stopped; // an unexpected error turns every hook into a pass-through
 private volatile float lastShortSide=1080f;
 private volatile boolean enabled=true;private volatile float shift=SHIFTS[1];private boolean settingsFailed;
 private Handler handler;private SensorManager sensors;private Sensor sensor;private boolean listening;
 private float[] reference;private long lastNs,idleSince;private float x,y,amount,pushedX,pushedY,pushedAmount,pushedOver=1f;
 private WallpaperTilt(XposedInterface xposed,ClassLoader loader)throws ReflectiveOperationException{
  this.xposed=xposed;
  Class<?> wallpaperController=loader.loadClass("com.android.server.wm.WallpaperController");
  Class<?> windowState=loader.loadClass("com.android.server.wm.WindowState");
  Class<?> token=loader.loadClass("com.android.server.wm.WallpaperWindowToken");
  Class<?> wms=loader.loadClass("com.android.server.wm.WindowManagerService");
  Class<?> displayContent=loader.loadClass("com.android.server.wm.DisplayContent");
  target=field(wallpaperController,"mWallpaperTarget");service=field(wallpaperController,"mService");
  tokens=field(wallpaperController,"mWallpaperTokens");display=field(wallpaperController,"mDisplayContent");
  isWallpaper=field(windowState,"mIsWallpaper");globalLock=field(wms,"mGlobalLock");context=field(wms,"mContext");
  owner=method(windowState,"getOwningPackage");parentFrame=method(windowState,"getParentFrame");
  tokenUpdate=method(token,"updateWallpaperOffset");rotation=method(displayContent,"getRotation");
  displayId=method(displayContent,"getDisplayId");windowDisplay=method(windowState,"getDisplayId");
  keyguardLocked=method(displayContent,"isKeyguardLocked");
  lastHScale=field(windowState,"mLastHScale");lastVScale=field(windowState,"mLastVScale");lastPosition=field(windowState,"mLastSurfacePosition");
  updateScale=method(windowState,"updateScaleIfNeeded");schedule=method(windowState,"scheduleAnimation");
  try{
   transitions=field(loader.loadClass("com.android.server.wm.WindowContainer"),"mTransitionController");
   inTransition=method(transitions.getType(),"inTransition");
  }catch(ReflectiveOperationException e){transitions=null;inTransition=null;xposed.log(Log.WARN,TAG,"Wallpaper tilt: transition state unavailable, no freeze during transitions");}
  // setWallpaperOffset has a single caller; keep it from being inlined there.
  xposed.deoptimize(method(wallpaperController,"updateWallpaperOffset",windowState));
  xposed.deoptimize(tokenUpdate);
  Method offset=method(windowState,"setWallpaperOffset",int.class,int.class,float.class);
  xposed.hook(offset).intercept(chain->{
   Object w=chain.getThisObject();
   if(stopped||!enabled||!isWallpaper.getBoolean(w)||(Integer)windowDisplay.invoke(w)!=0)return chain.proceed();
   synchronized(windows){windows.add(w);}
   Rect frame=(Rect)parentFrame.invoke(w);
   float side=Math.min(frame.width(),frame.height());
   if(side<=0f)return chain.proceed();
   lastShortSide=side;
   float s=shift,peak=s*side;
   int dx=(Integer)chain.getArg(0)+Math.round(outX*peak);
   int dy=(Integer)chain.getArg(1)+Math.round(outY*peak);
   // The overscan stays while the feature is on: only the shift fades in and
   // out with Home, so returning from an app never zooms the wallpaper. Only
   // the lock screen drops it (see evaluate).
   float scale=(Float)chain.getArg(2)*(1f+2f*s*OVERSCAN*over);
   return chain.proceed(new Object[]{dx,dy,scale});
  });
  hookMiuiScale(loader);
  // The private target setter is small enough for AOT to inline; watch its caller.
  xposed.hook(method(wallpaperController,"adjustWallpaperWindows")).intercept(chain->{
   Object c=chain.getThisObject(),before=target.get(c),r=chain.proceed();
   if(controller==null){if((Integer)displayId.invoke(display.get(c))==0)attach(c);return r;}
   Handler h=handler;if(h!=null&&c==controller&&target.get(c)!=before)h.post(this::evaluate);
   return r;
  });
 }
 /* HyperOS animates the wallpaper zoom (Home, Recents, app launch) by writing
  * the wallpaper surface matrix directly, from the offsets WindowManager last
  * received but without WindowManager's scale. Apply the same overscan there
  * so the zoom animation and the resting transform agree. */
 private void hookMiuiScale(ClassLoader loader){
  Class<?> animation;
  try{animation=loader.loadClass("com.android.server.wm.MiuiWallpaperSurfaceAnimation");}
  catch(ClassNotFoundException e){xposed.log(Log.INFO,TAG,"Wallpaper tilt: no HyperOS zoom animation");return;}
  try{
   Field owner=field(animation,"mDisplayContent");
   Class<?> displayContent=owner.getType();
   Method id=method(displayContent,"getDisplayId");
   Method update=method(animation,"updateScaleIfNeeded",android.view.SurfaceControl.class,Rect.class,float.class,float.class,float.class,android.graphics.Point.class);
   // Its callers (frame updates, reset, animation listeners) may inline the
   // private matrix writer; run them interpreted so the hook always applies.
   for(Method m:animation.getDeclaredMethods())xposed.deoptimize(m);
   for(int i=1;;i++){
    Class<?> inner;
    try{inner=loader.loadClass(animation.getName()+"$"+i);}catch(ClassNotFoundException e){break;}
    for(Method m:inner.getDeclaredMethods())xposed.deoptimize(m);
   }
   xposed.hook(update).intercept(chain->{
    Object d=owner.get(chain.getThisObject());
    if(stopped||!enabled||d==null||(Integer)id.invoke(d)!=0)return chain.proceed();
    Object[] args=chain.getArgs().toArray();
    args[2]=(Float)args[2]*(1f+2f*shift*OVERSCAN*over);
    return chain.proceed(args);
   });
   try{
    miuiAnimation=field(loader.loadClass("com.android.server.wm.MiuiWallpaperAnimationManager"),"mSurfaceAnimation").get(null);
    miuiAnimating=method(animation,"isAnimating");
   }catch(ReflectiveOperationException e){miuiAnimation=null;}
   xposed.log(Log.INFO,TAG,"Wallpaper tilt: HyperOS zoom animation adapted");
  }catch(ReflectiveOperationException e){
   xposed.log(Log.WARN,TAG,"Wallpaper tilt: HyperOS zoom animation not adapted: "+e);
  }
 }
 static void install(XposedInterface xposed,ClassLoader loader){
  try{new WallpaperTilt(xposed,loader);xposed.log(Log.INFO,TAG,"Wallpaper tilt hooks ready");}
  catch(Throwable t){xposed.log(Log.ERROR,TAG,"Wallpaper tilt disabled",t);}
 }
 private synchronized void attach(Object c){
  if(controller!=null)return;
  try{
   Context ctx=(Context)context.get(service.get(c));
   sensors=ctx.getSystemService(SensorManager.class);
   sensor=sensors==null?null:sensors.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR);
   if(sensor==null){xposed.log(Log.WARN,TAG,"Wallpaper tilt disabled: no game rotation vector sensor");return;}
   HandlerThread thread=new HandlerThread("HyperGlassTilt");thread.start();
   handler=new Handler(thread.getLooper());controller=c;
   ctx.getContentResolver().registerContentObserver(SETTINGS,false,new ContentObserver(handler){
    @Override public void onChange(boolean self){loadSettings();refresh();evaluate();}
   });
   handler.post(()->{loadSettings();refresh();evaluate();});
  }catch(Throwable t){xposed.log(Log.ERROR,TAG,"Wallpaper tilt attach failed",t);}
 }
 // Handler thread. The module app owns the settings; keep the last known
 // values while its provider is unavailable (early boot, reinstall).
 private void loadSettings(){
  Object c=controller;if(c==null)return;
  try(Cursor cursor=((Context)context.get(service.get(c))).getContentResolver().query(SETTINGS,null,null,null,null)){
   if(cursor==null||!cursor.moveToFirst())throw new IllegalStateException("empty settings");
   enabled=cursor.getInt(0)!=0;
   shift=SHIFTS[Math.max(0,Math.min(SHIFTS.length-1,cursor.getInt(1)))];
   settingsFailed=false;
  }catch(Throwable t){
   if(!settingsFailed)xposed.log(Log.WARN,TAG,"Wallpaper tilt settings unavailable: "+t);
   settingsFailed=true;
  }
 }
 // Handler thread: reapply the wallpaper transform. WindowState only sends
 // its matrix and position when they change, but another writer can replace
 // them (seen right after boot), so drop its cached values and send again.
 private void refresh(){
  Object c=controller;if(c==null)return;
  try{synchronized(globalLock.get(service.get(c))){reassert(c);}}
  catch(Throwable t){xposed.log(Log.ERROR,TAG,"Wallpaper tilt refresh failed",t);}
 }
 // Holding the WindowManager lock.
 private void reassert(Object c)throws ReflectiveOperationException{
  for(Object t:(List<?>)tokens.get(c))tokenUpdate.invoke(t);
  Object[] list;synchronized(windows){list=windows.toArray();}
  for(Object w:list){
   lastHScale.setFloat(w,-1f);lastVScale.setFloat(w,-1f);updateScale.invoke(w);
   ((android.graphics.Point)lastPosition.get(w)).set(Integer.MIN_VALUE,Integer.MIN_VALUE);
   schedule.invoke(w);
  }
 }
 // A reassert in the middle of HyperOS's own zoom animation would jump to the
 // resting matrix for a frame; wait until both it and the transition are done.
 private boolean miuiAnimating()throws ReflectiveOperationException{
  return miuiAnimation!=null&&(Boolean)miuiAnimating.invoke(miuiAnimation);
 }
 // Handler thread: start listening when Home becomes the wallpaper target.
 private void evaluate(){
  if(stopped||!enabled)return;
  Object c=controller;if(c==null)return;
  try{
   boolean home;
   synchronized(globalLock.get(service.get(c))){
    home=isHome(c);
    // The wallpaper app zooms its own window surface in when the screen turns
    // on, without the overscan; WindowManager then writes the resting zoom. The
    // lock screen has no tilt, so it goes without the overscan and that write
    // matches; Home fades the overscan back in with the shift.
    if(!home&&over!=0f&&(Boolean)keyguardLocked.invoke(display.get(c))){over=0f;pushedOver=0f;reassert(c);}
   }
   if(home&&!listening){pendingRefresh=true;reference=null;lastNs=0;idleSince=0;listening=sensors.registerListener(this,sensor,PERIOD_US,handler);}
  }catch(Throwable t){xposed.log(Log.ERROR,TAG,"Wallpaper tilt evaluate failed",t);}
 }
 private boolean isHome(Object c)throws ReflectiveOperationException{
  Object w=target.get(c);
  return w!=null&&HOME.equals(owner.invoke(w));
 }
 private boolean moving(Object c)throws ReflectiveOperationException{
  if(transitions==null)return false;
  Object t=transitions.get(display.get(c));
  return t!=null&&(Boolean)inTransition.invoke(t);
 }
 @Override public void onAccuracyChanged(Sensor s,int accuracy){}
 @Override public void onSensorChanged(SensorEvent e){
  Object c=controller;if(c==null)return;
  float[] q=quaternion(e.values);
  float dt=lastNs==0?0f:Math.min(0.1f,(e.timestamp-lastNs)*1e-9f);lastNs=e.timestamp;
  if(reference==null)reference=q;else reference=nlerp(reference,q,1f-(float)Math.exp(-dt/RECENTER));
  float[] d=multiply(conjugate(reference),q);
  if(d[3]<0f){d[0]=-d[0];d[1]=-d[1];d[2]=-d[2];}
  // Content of a layer behind the screen shifts against the rotation:
  // about device Y it moves along -X, about device X along +Y (up).
  float sx=-(float)Math.tanh(2f*d[1]/RANGE),sy=(float)Math.tanh(2f*d[0]/RANGE);
  try{
   synchronized(globalLock.get(service.get(c))){
    // Keep the wallpaper where a transition or HyperOS's zoom animation (Recents,
    // which needs no window transition) puts it: that animation writes the
    // surface matrix every frame from its own interpolated zoom, and a
    // WindowManager write in between would show the final zoom for a frame.
    if(moving(c)){wasMoving=true;frozenUntil=e.timestamp+CATCH_UP_NS;return;}
    if(miuiAnimating()){frozenUntil=e.timestamp+CATCH_UP_NS;return;}
    if(wasMoving){wasMoving=false;pendingRefresh=true;}
    if(pendingRefresh&&enabled&&!miuiAnimating()){pendingRefresh=false;reassert(c);}
    boolean home=isHome(c);
    float tx,ty;
    switch((Integer)rotation.invoke(display.get(c))){
     case 1:tx=sy;ty=sx;break;    // display x = device y, display up = -device x
     case 2:tx=-sx;ty=sy;break;
     case 3:tx=-sy;ty=-sx;break;
     default:tx=sx;ty=-sy;break;  // pixel y grows downwards
    }
    // After a freeze the attitude may have moved on; glide there instead of snapping.
    float follow=dt<=0f?1f:1f-(float)Math.exp(-dt/(e.timestamp<frozenUntil?FADE:FOLLOW)),fade=dt<=0f?0f:1f-(float)Math.exp(-dt/FADE);
    x+=(tx-x)*follow;y+=(ty-y)*follow;
    boolean on=home&&enabled;
    amount+=((on?1f:0f)-amount)*fade;
    if(!on&&amount<0.002f)amount=0f;
    if(on&&over<1f)over=over>0.998f?1f:over+(1f-over)*fade;
    outX=x*amount;outY=y*amount;
    float peak=shift*lastShortSide;
    if(Math.abs(outX-pushedX)*peak>=0.5f||Math.abs(outY-pushedY)*peak>=0.5f||Math.abs(amount-pushedAmount)>=0.002f||over!=pushedOver&&(over==1f||Math.abs(over-pushedOver)*shift*lastShortSide>=0.25f)||(amount==0f&&pushedAmount!=0f)){
     pushedX=outX;pushedY=outY;pushedAmount=amount;pushedOver=over;
     for(Object t:(List<?>)tokens.get(c))tokenUpdate.invoke(t);
    }
    if(on||amount>0f){idleSince=0;return;}
   }
   if(idleSince==0)idleSince=e.timestamp;
   else if(e.timestamp-idleSince>IDLE_NS){sensors.unregisterListener(this);listening=false;x=y=0f;}
  }catch(Throwable t){
   sensors.unregisterListener(this);listening=false;stopped=true;
   refresh();
   xposed.log(Log.ERROR,TAG,"Wallpaper tilt stopped",t);
  }
 }
 private static float[] quaternion(float[] v){
  float w=v.length>3?v[3]:(float)Math.sqrt(Math.max(0f,1f-v[0]*v[0]-v[1]*v[1]-v[2]*v[2]));
  return new float[]{v[0],v[1],v[2],w};
 }
 private static float[] conjugate(float[] q){return new float[]{-q[0],-q[1],-q[2],q[3]};}
 private static float[] multiply(float[] a,float[] b){
  return new float[]{
   a[3]*b[0]+a[0]*b[3]+a[1]*b[2]-a[2]*b[1],
   a[3]*b[1]-a[0]*b[2]+a[1]*b[3]+a[2]*b[0],
   a[3]*b[2]+a[0]*b[1]-a[1]*b[0]+a[2]*b[3],
   a[3]*b[3]-a[0]*b[0]-a[1]*b[1]-a[2]*b[2]};
 }
 private static float[] nlerp(float[] a,float[] b,float t){
  float dot=a[0]*b[0]+a[1]*b[1]+a[2]*b[2]+a[3]*b[3],s=dot<0f?-1f:1f;
  float[] r=new float[4];float n=0f;
  for(int i=0;i<4;i++){r[i]=a[i]+(s*b[i]-a[i])*t;n+=r[i]*r[i];}
  n=(float)Math.sqrt(n);for(int i=0;i<4;i++)r[i]/=n;
  return r;
 }
 private static Field field(Class<?> c,String name)throws NoSuchFieldException{
  for(Class<?> k=c;k!=null;k=k.getSuperclass())try{Field f=k.getDeclaredField(name);f.setAccessible(true);return f;}catch(NoSuchFieldException ignored){}
  throw new NoSuchFieldException(c.getName()+"."+name);
 }
 private static Method method(Class<?> c,String name,Class<?>... types)throws NoSuchMethodException{
  for(Class<?> k=c;k!=null;k=k.getSuperclass())try{Method m=k.getDeclaredMethod(name,types);m.setAccessible(true);return m;}catch(NoSuchMethodException ignored){}
  throw new NoSuchMethodException(c.getName()+"."+name);
 }
}

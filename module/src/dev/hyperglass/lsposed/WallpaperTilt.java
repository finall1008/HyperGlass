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
import android.view.SurfaceControl;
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
 static final float[] SHIFTS=State.SHIFTS; // peak shift per level, fraction of the shorter side
 private static final float OVERSCAN=1.1f;    // scale margin over the peak shift
 private static final int PERIOD_US=16_667;
 private final XposedInterface xposed;
 private final Field target,service,tokens,display,isWallpaper,globalLock,context;
 private final Method owner,parentFrame,tokenUpdate,rotation,displayId,windowDisplay,keyguardLocked;
 private Method inTransition,isCollecting;private Field transitions;
 private final Field lastHScale,lastVScale,lastPosition,removed,surfaceControl;private final Method updateScale,schedule;
 private Field shouldScale,zoomOut,minScale,maxScale;
 private Field portraitX,portraitY,portraitScale;
 private final Set<Object> windows=Collections.newSetFromMap(new WeakHashMap<>());
 private Object miuiAnimation;private Method miuiAnimating;
 private final State state=new State();
 private volatile Object controller;
 private volatile boolean stopped; // an unexpected error turns every hook into a pass-through
 private volatile float lastShortSide=1080f;
 private volatile boolean enabled=true;private volatile float shift=SHIFTS[1];private boolean settingsFailed;
 private Handler handler;private SensorManager sensors;private Sensor sensor;private boolean listening;
 /* Pure tilt state machine. Leaving Home for an app holds the last desktop
  * offset instead of recentering in the background so the launcher's cached
  * return-snapshot backdrop matches the live wallpaper on landing. Transitions,
  * HyperOS zoom animations and a short settle tail freeze the offset while
  * tracking the current device attitude, then thaw seamlessly from the held
  * bias without snapping toward the gesture motion. */
 static final class State {
  static final float[] SHIFTS={0.015f,0.025f,0.035f};
  static final float RANGE=0.35f;      // rotation (rad) that reaches the peak
  static final float RECENTER=2f;      // reference attitude and held-offset follow time (s)
  static final float FOLLOW=0.08f;     // output smoothing (s)
  static final float FADE=0.25f;       // unlock / enable fade-in (s)
  static final long SETTLE_NS=250_000_000L;    // post-transition hold covering launcher handoff tail
  static final long IDLE_NS=1_000_000_000L;
  static final int ACTION_NONE=0,ACTION_REASSERT=1,ACTION_UPDATE=2,ACTION_UNREGISTER=4;
  float[] reference;
  long lastNs,idleSince,thawAtNs;
  float x,y,biasX,biasY,amount,pushedX,pushedY,pushedOver=1f;
  int lastRotation=-1;
  boolean wasHome,wasAnimating,pendingRefresh,needSettle;
  volatile float outX,outY,over=1f; // over: share of the overscan in effect

  // Some live engines opt out of WindowManager zoom, but HyperOS still
  // scales their surface directly on wake. Start at that zoom, not unity.
  float scale(float base,float shift,float wakeZoom){
   float margin=2f*shift*OVERSCAN;
   return base*(1f+margin*over+(wakeZoom-1f)*(1f-over));
  }

  void freezeOffset(){
   biasX=outX;biasY=outY;x=0f;y=0f;
  }

  boolean hasOffset(){
   return outX!=0f||outY!=0f||biasX!=0f||biasY!=0f||x!=0f||y!=0f||pushedX!=0f||pushedY!=0f;
  }

  void clearOffset(){
   x=y=biasX=biasY=outX=outY=pushedX=pushedY=amount=0f;
   reference=null;lastNs=0;idleSince=0;thawAtNs=0;needSettle=false;
  }

  void lockScreen(){
   clearOffset();over=0f;pushedOver=0f;lastRotation=-1;wasHome=false;wasAnimating=false;pendingRefresh=false;
  }

  void onDisabled(){
   clearOffset();wasHome=false;wasAnimating=false;pendingRefresh=false;
  }

  void onTargetChanged(boolean home,boolean listening){
   if(home){
    if(!wasHome){
     needSettle=true;
     pendingRefresh=true;
     if(!listening){reference=null;lastNs=0;idleSince=0;}
    }
    wasHome=true;
   }else{
    if(wasHome)freezeOffset();
    wasHome=false;
   }
  }

  int step(float[] values,long nowNs,boolean home,boolean enabled,boolean locked,boolean animating,int rot,float shift,float shortSide){
   float[] q=quaternion(values);
   float dt=lastNs==0?0f:Math.min(0.1f,Math.max(0f,(nowNs-lastNs)*1e-9f));
   lastNs=nowNs;
   if(!enabled){
    onDisabled();
    return ACTION_UNREGISTER;
   }
   if(!home&&locked){
    boolean changed=over!=0f||hasOffset();
    lockScreen();
    return (changed?ACTION_REASSERT:ACTION_NONE)|ACTION_UNREGISTER;
   }
   if(home&&!wasHome){
    wasHome=true;needSettle=true;pendingRefresh=true;
   }else if(!home&&wasHome){
    wasHome=false;freezeOffset();
   }
   if(needSettle){
    needSettle=false;
    thawAtNs=Math.max(thawAtNs,nowNs+SETTLE_NS);
   }
   if(animating){
    freezeOffset();
    reference=q;
    wasAnimating=true;
    idleSince=0;
    thawAtNs=Math.max(thawAtNs,nowNs+SETTLE_NS);
    return ACTION_NONE;
   }
   int action=ACTION_NONE;
   if(wasAnimating){wasAnimating=false;pendingRefresh=true;}
   if(home&&lastRotation!=-1&&lastRotation!=rot){
    clearOffset();
    lastRotation=rot;
    pendingRefresh=true;
   }
   if(pendingRefresh){
    pendingRefresh=false;
    pushedX=outX;pushedY=outY;pushedOver=over;
    action|=ACTION_REASSERT;
   }
   if(!home){
    freezeOffset();
    reference=q;
    if(idleSince==0)idleSince=nowNs;
    else if(nowNs-idleSince>IDLE_NS){idleSince=0;reference=null;lastNs=0;thawAtNs=0;action|=ACTION_UNREGISTER;}
    return action;
   }
   lastRotation=rot;
   idleSince=0;
   if(nowNs<thawAtNs){
    freezeOffset();
    reference=q;
    return action;
   }
   if(reference==null)reference=q;
   else reference=nlerp(reference,q,1f-(float)Math.exp(-dt/RECENTER));
   float[] d=multiply(conjugate(reference),q);
   if(d[3]<0f){d[0]=-d[0];d[1]=-d[1];d[2]=-d[2];}
   // Content of a layer behind the screen shifts against the rotation:
   // about device Y it moves along -X, about device X along +Y (up).
   float sx=-(float)Math.tanh(2f*d[1]/RANGE),sy=(float)Math.tanh(2f*d[0]/RANGE);
   float tx,ty;
   switch(rot){
    case 1:tx=sy;ty=sx;break;    // display x = device y, display up = -device x
    case 2:tx=-sx;ty=sy;break;
    case 3:tx=-sy;ty=-sx;break;
    default:tx=sx;ty=-sy;break;  // pixel y grows downwards
   }
   float follow=dt<=0f?1f:1f-(float)Math.exp(-dt/FOLLOW);
   float fade=dt<=0f?0f:1f-(float)Math.exp(-dt/FADE);
   float decay=dt<=0f?1f:(float)Math.exp(-dt/RECENTER);
   x+=(tx-x)*follow;y+=(ty-y)*follow;
   biasX*=decay;biasY*=decay;
   if(Math.abs(biasX)<0.0005f)biasX=0f;
   if(Math.abs(biasY)<0.0005f)biasY=0f;
   if(amount<1f)amount=amount>0.998f?1f:amount+(1f-amount)*fade;
   if(over<1f)over=over>0.998f?1f:over+(1f-over)*fade;
   outX=clamp(x*amount+biasX);
   outY=clamp(y*amount+biasY);
   float peak=shift*shortSide;
   boolean moved=Math.abs(outX-pushedX)*peak>=0.5f||Math.abs(outY-pushedY)*peak>=0.5f
    ||(outX==0f&&pushedX!=0f)||(outY==0f&&pushedY!=0f);
   boolean scaled=over!=pushedOver&&(over==1f||Math.abs(over-pushedOver)*shift*shortSide>=0.25f);
   if(moved||scaled){
    pushedX=outX;pushedY=outY;pushedOver=over;
    if((action&ACTION_REASSERT)==0)action|=ACTION_UPDATE;
   }
   return action;
  }

  private static float clamp(float v){return v<-1f?-1f:(v>1f?1f:v);}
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
 }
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
  removed=field(windowState,"mRemoved");surfaceControl=field(windowState,"mSurfaceControl");
  updateScale=method(windowState,"updateScaleIfNeeded");schedule=method(windowState,"scheduleAnimation");
  try{
   shouldScale=field(windowState,"mShouldScaleWallpaper");
   zoomOut=field(windowState,"mWallpaperZoomOut");
   minScale=field(wallpaperController,"mMinWallpaperScale");
   maxScale=field(wallpaperController,"mMaxWallpaperScale");
  }catch(ReflectiveOperationException e){
   maxScale=null;
   xposed.log(Log.WARN,TAG,"Wallpaper tilt: wake zoom unavailable, using default fade");
  }
  try{
   portraitX=field(windowState,"mPortraitXOffset");
   portraitY=field(windowState,"mPortraitYOffset");
   portraitScale=field(windowState,"mPortraitWallpaperScale");
  }catch(ReflectiveOperationException ignored){portraitX=portraitY=portraitScale=null;}
  try{
   transitions=field(loader.loadClass("com.android.server.wm.WindowContainer"),"mTransitionController");
   inTransition=method(transitions.getType(),"inTransition");
   try{isCollecting=method(transitions.getType(),"isCollecting");}
   catch(ReflectiveOperationException ignored){isCollecting=null;}
  }catch(ReflectiveOperationException e){transitions=null;inTransition=null;isCollecting=null;xposed.log(Log.WARN,TAG,"Wallpaper tilt: transition state unavailable, no freeze during transitions");}
  // setWallpaperOffset has a single caller; keep it from being inlined there.
  xposed.deoptimize(method(wallpaperController,"updateWallpaperOffset",windowState));
  xposed.deoptimize(tokenUpdate);
  Method offset=method(windowState,"setWallpaperOffset",int.class,int.class,float.class);
  xposed.hook(offset).intercept(chain->{
   Object w=chain.getThisObject();
   if(stopped||!enabled||!isWallpaper.getBoolean(w)||(Integer)windowDisplay.invoke(w)!=0)return chain.proceed();
   if(!removed.getBoolean(w))synchronized(windows){windows.add(w);}
   Rect frame=(Rect)parentFrame.invoke(w);
   float side=Math.min(frame.width(),frame.height());
   if(side<=0f)return chain.proceed();
   lastShortSide=side;
   float s=shift,peak=s*side;
   int dx=(Integer)chain.getArg(0)+Math.round(state.outX*peak);
   int dy=(Integer)chain.getArg(1)+Math.round(state.outY*peak);
   float wakeZoom=1f;
   Object c=controller;
   if(c!=null&&state.over<1f&&state.wasHome&&maxScale!=null&&!shouldScale.getBoolean(w)){
    // Mirror zoomOutToScale without consuming its one-shot caller override.
    float zoom=zoomOut.getFloat(w);
    if(zoom>=0f&&zoom<=1f){
     float min=minScale.getFloat(c);
     wakeZoom=min+(maxScale.getFloat(c)-min)*(1f-zoom);
    }
   }
   float scale=state.scale((Float)chain.getArg(2),s,wakeZoom);
   Object r=chain.proceed(new Object[]{dx,dy,scale});
   // HyperOS's setPortraitWallpaperOffset ignores negative dy, leaving
   // MiuiWallpaperSurfaceAnimation with a stale offset that snaps on landing.
   if(portraitX!=null&&frame.height()>=frame.width()){
    portraitX.setInt(w,dx);portraitY.setInt(w,dy);portraitScale.setFloat(w,scale);
   }
   return r;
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
    args[2]=state.scale((Float)args[2],shift,1f);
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
 interface WindowOps {
  boolean isRemoved(Object w)throws ReflectiveOperationException;
  boolean hasSurface(Object w)throws ReflectiveOperationException;
  void apply(Object w)throws ReflectiveOperationException;
  // Skip stale or surfaceless wallpaper windows (e.g. after wallpaper service
  // restarts) before WindowState.updateScaleIfNeeded touches mSurfaceControl.
  static void reassert(Set<Object> tracked,WindowOps ops)throws ReflectiveOperationException{
   Object[] list;synchronized(tracked){list=tracked.toArray();}
   for(Object w:list){
    if(ops.isRemoved(w)){synchronized(tracked){tracked.remove(w);}continue;}
    if(!ops.hasSurface(w))continue;
    ops.apply(w);
   }
  }
 }
 // Holding the WindowManager lock.
 private void reassert(Object c)throws ReflectiveOperationException{
  for(Object t:(List<?>)tokens.get(c))tokenUpdate.invoke(t);
  WindowOps.reassert(windows,new WindowOps(){
   @Override public boolean isRemoved(Object w)throws ReflectiveOperationException{
    return removed.getBoolean(w);
   }
   @Override public boolean hasSurface(Object w)throws ReflectiveOperationException{
    SurfaceControl sc=(SurfaceControl)surfaceControl.get(w);
    return sc!=null&&sc.isValid();
   }
   @Override public void apply(Object w)throws ReflectiveOperationException{
    lastHScale.setFloat(w,-1f);lastVScale.setFloat(w,-1f);updateScale.invoke(w);
    android.graphics.Point p=(android.graphics.Point)lastPosition.get(w);
    if(p!=null)p.set(Integer.MIN_VALUE,Integer.MIN_VALUE);
    schedule.invoke(w);
   }
  });
 }
 // A reassert in the middle of HyperOS's own zoom animation would jump to the
 // resting matrix for a frame; wait until both it and the transition are done.
 private boolean miuiAnimating()throws ReflectiveOperationException{
  return miuiAnimation!=null&&(Boolean)miuiAnimating.invoke(miuiAnimation);
 }
 private void stopListening(){
  if(listening&&sensors!=null){sensors.unregisterListener(this);listening=false;}
 }
 // Handler thread: start listening when Home becomes the wallpaper target.
 private void evaluate(){
  if(stopped)return;
  if(!enabled){stopListening();state.onDisabled();return;}
  Object c=controller;if(c==null)return;
  try{
   boolean home,locked;
   synchronized(globalLock.get(service.get(c))){
    home=isHome(c);
    locked=(Boolean)keyguardLocked.invoke(display.get(c));
    // The wallpaper app zooms its own window surface in when the screen turns
    // on, without the overscan; WindowManager then writes the resting zoom. The
    // lock screen has no tilt, so it goes without the overscan and offset and
    // that write matches; Home fades the overscan back in with the shift.
    if(!home&&locked){
     boolean changed=state.over!=0f||state.hasOffset();
     state.lockScreen();
     if(changed)reassert(c);
    }else{
     state.onTargetChanged(home,listening);
    }
   }
   if(!home&&locked){stopListening();return;}
   if(home&&!listening)listening=sensors.registerListener(this,sensor,PERIOD_US,handler);
  }catch(Throwable t){xposed.log(Log.ERROR,TAG,"Wallpaper tilt evaluate failed",t);}
 }
 private boolean isHome(Object c)throws ReflectiveOperationException{
  Object w=target.get(c);
  return w!=null&&HOME.equals(owner.invoke(w));
 }
 private boolean moving(Object c)throws ReflectiveOperationException{
  if(transitions==null)return false;
  Object t=transitions.get(display.get(c));
  if(t==null)return false;
  if((Boolean)inTransition.invoke(t))return true;
  return isCollecting!=null&&(Boolean)isCollecting.invoke(t);
 }
 @Override public void onAccuracyChanged(Sensor s,int accuracy){}
 @Override public void onSensorChanged(SensorEvent e){
  Object c=controller;if(c==null)return;
  try{
   int action;
   synchronized(globalLock.get(service.get(c))){
    Object d=display.get(c);
    boolean home=isHome(c);
    boolean locked=(Boolean)keyguardLocked.invoke(d);
    boolean animating=moving(c)||miuiAnimating();
    int rot=(Integer)rotation.invoke(d);
    action=state.step(e.values,e.timestamp,home,enabled,locked,animating,rot,shift,lastShortSide);
    if((action&State.ACTION_REASSERT)!=0)reassert(c);
    if((action&State.ACTION_UPDATE)!=0)for(Object t:(List<?>)tokens.get(c))tokenUpdate.invoke(t);
   }
   if((action&State.ACTION_UNREGISTER)!=0)stopListening();
  }catch(Throwable t){
   stopListening();stopped=true;
   refresh();
   xposed.log(Log.ERROR,TAG,"Wallpaper tilt stopped",t);
  }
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

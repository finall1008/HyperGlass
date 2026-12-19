package dev.hyperglass.lsposed;
import java.util.Collections;
import java.util.Set;
import java.util.WeakHashMap;
/* Host unit tests for WallpaperTilt.State transition freeze, held-offset
 * handoff, lock-screen behavior and stale-window reassert handling.
 * Compiled by build.py. */
public final class test_tilt {
 private static final long STEP_NS=16_666_667L;
 private static final float SHIFT=WallpaperTilt.State.SHIFTS[1];
 private static final float SIDE=1080f;

 private static float[] rotY(double rad){
  return new float[]{0f,(float)Math.sin(rad/2.0),0f,(float)Math.cos(rad/2.0)};
 }
 private static float[] rotXY(double rx,double ry){
  double cx=Math.cos(rx/2.0),sx=Math.sin(rx/2.0);
  double cy=Math.cos(ry/2.0),sy=Math.sin(ry/2.0);
  return new float[]{(float)(sx*cy),(float)(cx*sy),(float)(sx*sy),(float)(cx*cy)};
 }
 private static void check(boolean cond,String message){
  if(!cond)throw new AssertionError(message);
 }
 private static void near(float a,float b,float eps,String message){
  if(Math.abs(a-b)>eps)throw new AssertionError(message+": expected "+b+" got "+a);
 }

 private static long settleHome(WallpaperTilt.State s,long t,float[] q){
  s.onTargetChanged(true,false);
  // First event triggers initial reassert and starts settle window.
  int first=s.step(q,t,true,true,false,false,0,SHIFT,SIDE);
  check((first&WallpaperTilt.State.ACTION_REASSERT)!=0,"initial home entry reasserts");
  for(int i=0;i<30;i++){
   t+=STEP_NS;
   s.step(q,t,true,true,false,false,0,SHIFT,SIDE);
  }
  return t;
 }

 private static void testReturnFreezeAndHeldOffset(){
  WallpaperTilt.State s=new WallpaperTilt.State();
  long t=1_000_000_000L;
  float[] neutral=rotY(0);
  t=settleHome(s,t,neutral);
  // Tilt device while on Home to build a clear non-zero wallpaper offset.
  float[] tilted=rotXY(0.18,-0.25);
  for(int i=0;i<25;i++){
   t+=STEP_NS;
   s.step(tilted,t,true,true,false,false,0,SHIFT,SIDE);
  }
  float leaveX=s.outX,leaveY=s.outY;
  check(leaveX>0.35f&&leaveY<-0.25f,"home tilt reached non-zero offset: "+leaveX+","+leaveY);

  // Open an app: transition freezes immediately, then target leaves Home.
  for(int i=0;i<10;i++){
   t+=STEP_NS;
   float[] jerk=rotXY(0.45,0.40);
   int act=s.step(jerk,t,true,true,false,true,0,SHIFT,SIDE);
   check(act==WallpaperTilt.State.ACTION_NONE,"opening transition emits no updates");
   near(s.outX,leaveX,1e-6f,"opening transition holds X");
   near(s.outY,leaveY,1e-6f,"opening transition holds Y");
  }
  s.onTargetChanged(false,true);
  // Spend >1.5s inside the app while rotating the phone: offset must NOT decay
  // to zero, and the sensor must eventually unregister.
  boolean unregistered=false;
  for(int i=0;i<90;i++){
   t+=STEP_NS;
   int act=s.step(rotXY(-0.30,0.35),t,false,true,false,false,0,SHIFT,SIDE);
   near(s.outX,leaveX,1e-6f,"in-app holds leave X");
   near(s.outY,leaveY,1e-6f,"in-app holds leave Y");
   near(s.over,1f,1e-6f,"in-app keeps overscan");
   if((act&WallpaperTilt.State.ACTION_UNREGISTER)!=0){unregistered=true;break;}
  }
  check(unregistered,"in-app unregisters sensor after idle timeout");

  // 10 seconds later, one-handed return gesture starts while phone swings strongly.
  t+=10_000_000_000L;
  s.onTargetChanged(true,false);
  float[] gestureEnd=rotXY(-0.45,0.50);
  for(int i=0;i<30;i++){
   t+=STEP_NS;
   float frac=i/29f;
   float[] swing=rotXY(-0.45*frac,0.50*frac);
   int act=s.step(swing,t,true,true,false,true,0,SHIFT,SIDE);
   check(act==WallpaperTilt.State.ACTION_NONE,"return animation emits no updates");
   near(s.outX,leaveX,1e-6f,"return animation holds leave X");
   near(s.outY,leaveY,1e-6f,"return animation holds leave Y");
  }
  // WM transition / MiuiWallpaperSurfaceAnimation ends: reassert fires once with
  // the exact leave offset, and offset stays frozen through SETTLE_NS tail.
  t+=STEP_NS;
  int endAct=s.step(gestureEnd,t,true,true,false,false,0,SHIFT,SIDE);
  check((endAct&WallpaperTilt.State.ACTION_REASSERT)!=0,"transition end reasserts matrix");
  check((endAct&WallpaperTilt.State.ACTION_UPDATE)==0,"transition end does not push new tilt");
  near(s.outX,leaveX,1e-6f,"landing frame matches leave X");
  near(s.outY,leaveY,1e-6f,"landing frame matches leave Y");

  // Still inside the 250ms settle tail while hand finishes settling: stays frozen.
  for(int i=0;i<12;i++){
   t+=STEP_NS;
   int act=s.step(rotXY(-0.55,0.60),t,true,true,false,false,0,SHIFT,SIDE);
   check(act==WallpaperTilt.State.ACTION_NONE,"settle tail stays silent");
   near(s.outX,leaveX,1e-6f,"settle tail holds leave X");
   near(s.outY,leaveY,1e-6f,"settle tail holds leave Y");
  }

  // Advance past settle tail with phone held steady at its new pose:
  // first thawed frame must be continuous (no snap toward gesture angle or zero).
  float[] settledPose=rotXY(-0.55,0.60);
  for(int i=0;i<4;i++){
   t+=STEP_NS;
   s.step(settledPose,t,true,true,false,false,0,SHIFT,SIDE);
  }
  check(Math.abs(s.outX-leaveX)<0.03f,"thaw is continuous in X: "+s.outX+" vs "+leaveX);
  check(Math.abs(s.outY-leaveY)<0.03f,"thaw is continuous in Y: "+s.outY+" vs "+leaveY);
  // Specifically, it must NOT pull in the negative-X / positive-Y direction of gestureEnd.
  check(s.outX>leaveX*0.9f&&s.outY<leaveY*0.9f,"thaw does not snap toward gesture swing");

  // Holding steady for several seconds gently recenters the held bias to 0.
  for(int i=0;i<500;i++){
   t+=STEP_NS;
   s.step(settledPose,t,true,true,false,false,0,SHIFT,SIDE);
  }
  near(s.outX,0f,0.02f,"steady phone recenters X");
  near(s.outY,0f,0.02f,"steady phone recenters Y");

  // Immediate tilt after thaw responds promptly and stays clamped in [-1, 1].
  float[] sharp=rotXY(-0.55+0.40,0.60-0.60);
  for(int i=0;i<15;i++){
   t+=STEP_NS;
   s.step(sharp,t,true,true,false,false,0,SHIFT,SIDE);
  }
  check(s.outX>0.3f&&s.outX<=1f&&s.outY<-0.2f&&s.outY>=-1f,"post-thaw tilt responds smoothly within [-1,1]");
 }

 private static void testQuickReturnAndChainedLaunch(){
  WallpaperTilt.State s=new WallpaperTilt.State();
  long t=2_000_000_000L;
  t=settleHome(s,t,rotY(0));
  for(int i=0;i<20;i++){
   t+=STEP_NS;
   s.step(rotY(-0.22),t,true,true,false,false,0,SHIFT,SIDE);
  }
  float leaveX=s.outX;
  check(leaveX>0.3f,"quick-return setup has offset");
  // Leave Home for only 300ms (sensor still listening), then return.
  s.onTargetChanged(false,true);
  for(int i=0;i<18;i++){
   t+=STEP_NS;
   int act=s.step(rotY(0.35),t,false,true,false,false,0,SHIFT,SIDE);
   check((act&WallpaperTilt.State.ACTION_UNREGISTER)==0,"still listening during short stay");
   near(s.outX,leaveX,1e-6f,"short stay holds leave X");
  }
  s.onTargetChanged(true,true);
  // Even if animating is briefly false, settle tail protects the handoff.
  for(int i=0;i<10;i++){
   t+=STEP_NS;
   s.step(rotY(0.50),t,true,true,false,false,0,SHIFT,SIDE);
   near(s.outX,leaveX,1e-6f,"short return holds leave X through settle");
  }
  // Launch another app before settle expires: offset remains identical.
  s.step(rotY(-0.40),t+STEP_NS,true,true,false,true,0,SHIFT,SIDE);
  near(s.outX,leaveX,1e-6f,"chained launch preserves leave X");
 }

 private static void testLockScreenAndRotationAndDisable(){
  WallpaperTilt.State s=new WallpaperTilt.State();
  long t=3_000_000_000L;
  t=settleHome(s,t,rotY(0));
  for(int i=0;i<20;i++){
   t+=STEP_NS;
   s.step(rotY(-0.25),t,true,true,false,false,0,SHIFT,SIDE);
  }
  check(s.outX>0.3f,"pre-lock offset established");
  // Locking the screen clears both offset and overscan.
  t+=STEP_NS;
  int lockAct=s.step(rotY(-0.25),t,false,true,true,false,0,SHIFT,SIDE);
  check((lockAct&WallpaperTilt.State.ACTION_REASSERT)!=0&&(lockAct&WallpaperTilt.State.ACTION_UNREGISTER)!=0,"lock reasserts and unregisters");
  near(s.outX,0f,1e-6f,"lock clears X");
  near(s.over,0f,1e-6f,"lock drops overscan");
  // Unlocking returns to Home: overscan stays 0 through transition and settle, then fades in.
  t+=5_000_000_000L;
  s.onTargetChanged(true,false);
  for(int i=0;i<10;i++){
   t+=STEP_NS;
   s.step(rotY(0),t,true,true,false,true,0,SHIFT,SIDE);
   near(s.over,0f,1e-6f,"unlock transition keeps overscan at 0");
  }
  for(int i=0;i<80;i++){
   t+=STEP_NS;
   s.step(rotY(0),t,true,true,false,false,0,SHIFT,SIDE);
  }
  near(s.over,1f,0.05f,"home fades overscan back to 1");

  // Rotation change while away clears the stale portrait offset on return.
  for(int i=0;i<20;i++){
   t+=STEP_NS;
   s.step(rotY(-0.25),t,true,true,false,false,0,SHIFT,SIDE);
  }
  check(s.outX>0.3f,"pre-rotation offset established");
  s.onTargetChanged(false,true);
  t+=STEP_NS;
  s.step(rotY(-0.25),t,false,true,false,false,1,SHIFT,SIDE);
  s.onTargetChanged(true,true);
  t+=STEP_NS;
  int rotAct=s.step(rotY(-0.25),t,true,true,false,false,1,SHIFT,SIDE);
  check((rotAct&WallpaperTilt.State.ACTION_REASSERT)!=0,"rotation change triggers reassert");
  near(s.outX,0f,1e-6f,"rotation change clears stale offset");

  // Disabling clears offset and unregisters.
  for(int i=0;i<35;i++){
   t+=STEP_NS;
   s.step(rotY(-0.50),t,true,true,false,false,1,SHIFT,SIDE);
  }
  check(Math.abs(s.outY)>0.2f,"landscape tilt active");
  t+=STEP_NS;
  int offAct=s.step(rotY(-0.50),t,true,false,false,false,1,SHIFT,SIDE);
  check((offAct&WallpaperTilt.State.ACTION_UNREGISTER)!=0,"disable unregisters");
  near(s.outX,0f,1e-6f,"disable clears X");
  near(s.outY,0f,1e-6f,"disable clears Y");
 }

 private static final class FakeWindow {
  boolean removed;
  boolean validSurface;
  int applied;
  FakeWindow(boolean removed,boolean validSurface){
   this.removed=removed;this.validSurface=validSurface;
  }
 }

 private static void testReassertSkipsStaleAndSurfacelessWindows()throws ReflectiveOperationException{
  Set<Object> tracked=Collections.newSetFromMap(new WeakHashMap<>());
  FakeWindow dead=new FakeWindow(true,false);
  FakeWindow pending=new FakeWindow(false,false);
  FakeWindow live=new FakeWindow(false,true);
  tracked.add(dead);
  tracked.add(pending);
  tracked.add(live);
  WallpaperTilt.WindowOps ops=new WallpaperTilt.WindowOps(){
   @Override public boolean isRemoved(Object w){return ((FakeWindow)w).removed;}
   @Override public boolean hasSurface(Object w){return ((FakeWindow)w).validSurface;}
   @Override public void apply(Object w){
    FakeWindow fw=(FakeWindow)w;
    if(fw.removed||!fw.validSurface)throw new NullPointerException("SurfaceControl null/released");
    fw.applied++;
   }
  };
  WallpaperTilt.WindowOps.reassert(tracked,ops);
  check(!tracked.contains(dead),"removed wallpaper window is pruned from tracked set");
  check(tracked.contains(pending),"surfaceless non-removed window stays tracked until surface arrives");
  check(tracked.contains(live),"live wallpaper window stays tracked");
  check(dead.applied==0,"removed wallpaper window is not reasserted");
  check(pending.applied==0,"surfaceless wallpaper window is skipped without throwing");
  check(live.applied==1,"live wallpaper window is reasserted");

  // Once the pending window receives a valid surface, subsequent reassert applies to it.
  pending.validSurface=true;
  WallpaperTilt.WindowOps.reassert(tracked,ops);
  check(pending.applied==1,"window is reasserted once surface becomes valid");
  check(live.applied==2,"live window continues to be reasserted");
 }

 private static void testLiveWallpaperUnlock(){
  for(float shift:WallpaperTilt.State.SHIFTS){
   WallpaperTilt.State s=new WallpaperTilt.State();
   float desktop=s.scale(1f,shift,1.05f);
   near(desktop,1f+2.2f*shift,1e-6f,"configured Home margin");
   s.lockScreen();
   near(s.scale(1f,shift,1f),1f,1e-6f,"lock surface has no margin");
   float last=1.05f;
   s.onTargetChanged(true,false);
   for(int i=0;i<120;i++){
    int action=s.step(rotY(i<10?0.2:0),STEP_NS*(i+1),true,true,false,i<10,0,shift,SIDE);
    if(i==10)check((action&WallpaperTilt.State.ACTION_REASSERT)!=0,"first resting matrix reapplied");
    float scale=s.scale(1f,shift,1.05f);
    check(Math.abs(scale-desktop)<=Math.abs(last-desktop)+1e-6f,"no reverse zoom during unlock");
    check(Math.abs(scale-last)<0.002f,"no single-frame jump");
    last=scale;
    near(s.scale(1.05f,shift,1f),1.05f*s.scale(1f,shift,1f),1e-6f,"avoid double zoom");
    if(i<24){
     near(scale,1.05f,1e-6f,"keep live wake zoom until settle");
     near(s.scale(1f,shift,1f),1f,1e-6f,"shared margin waits for settle");
     near(s.outX,0f,1e-6f,"gesture ignored during unlock");
    }
    if(i==30)check(s.scale(1f,shift,1f)>1f&&s.scale(1f,shift,1f)<desktop,"shared margin fades");
   }
   near(last,desktop,1e-6f,"live margin restored");
   near(s.scale(1f,shift,1f),desktop,1e-6f,"static margin restored");
  }
 }

 public static void main(String[] args)throws ReflectiveOperationException{
  testReturnFreezeAndHeldOffset();
  testQuickReturnAndChainedLaunch();
  testLockScreenAndRotationAndDisable();
  testLiveWallpaperUnlock();
  testReassertSkipsStaleAndSurfacelessWindows();
  System.out.println("PASS wallpaper tilt holds exit offset across app stays, freezes through return and settle tail, thaws continuously without gesture snap, resets on lock/rotation/disable, and skips stale/surfaceless windows on reassert");
 }
}

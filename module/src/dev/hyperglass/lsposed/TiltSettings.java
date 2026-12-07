package dev.hyperglass.lsposed;
import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
/* Wallpaper tilt settings, read by system_server through this provider. The
 * provider is not exported; the system and root uids may use it. */
public final class TiltSettings extends ContentProvider {
 static final int LEVELS=3;
 static SharedPreferences prefs(Context context){
  return context.createDeviceProtectedStorageContext().getSharedPreferences("wallpaper-tilt",Context.MODE_PRIVATE);
 }
 static boolean enabled(Context context){return prefs(context).getBoolean("enabled",true);}
 static int level(Context context){return Math.max(0,Math.min(LEVELS-1,prefs(context).getInt("level",1)));}
 static void store(Context context,boolean enabled,int level){
  prefs(context).edit().putBoolean("enabled",enabled).putInt("level",level).commit();
  context.getContentResolver().notifyChange(WallpaperTilt.SETTINGS,null);
 }
 @Override public boolean onCreate(){return true;}
 @Override public Cursor query(Uri uri,String[] projection,String selection,String[] args,String order){
  MatrixCursor cursor=new MatrixCursor(new String[]{"enabled","level"});
  cursor.addRow(new Object[]{enabled(getContext())?1:0,level(getContext())});
  return cursor;
 }
 @Override public String getType(Uri uri){return null;}
 @Override public Uri insert(Uri uri,ContentValues values){throw new UnsupportedOperationException();}
 @Override public int delete(Uri uri,String selection,String[] args){throw new UnsupportedOperationException();}
 // Not exported: only the system and root uids reach this, e.g. the visual
 // acceptance harness pausing the tilt while it compares wallpaper pixels.
 @Override public int update(Uri uri,ContentValues values,String selection,String[] args){
  Context context=getContext();
  Integer enabled=values.getAsInteger("enabled"),level=values.getAsInteger("level");
  store(context,enabled==null?enabled(context):enabled!=0,level==null?level(context):Math.max(0,Math.min(LEVELS-1,level)));
  return 1;
 }
}

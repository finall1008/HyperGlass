package dev.hyperglass.lsposed;
import android.app.Activity;
import android.content.ComponentName;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.ScrollView;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
public final class MainActivity extends Activity {
 private ComponentName launcherAlias;
 private Button toggle,monochrome,badges,tilt,tiltLevel;
 private File monochromeSetting,badgeSetting;
 @Override public void onCreate(Bundle state) {
  super.onCreate(state);
  launcherAlias=new ComponentName(this,getPackageName()+".Launcher");
  int pad=(int)(24*getResources().getDisplayMetrics().density);
  LinearLayout layout=new LinearLayout(this);
  layout.setOrientation(LinearLayout.VERTICAL);
  layout.setPadding(pad,pad,pad,pad);
  TextView text=new TextView(this);
  text.setTextSize(18);
  text.setText(getString(R.string.intro,versionName()));
  layout.addView(text);
  toggle=new Button(this);
  toggle.setOnClickListener(view->setLauncherHidden(!isLauncherHidden()));
  layout.addView(toggle,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,ViewGroup.LayoutParams.WRAP_CONTENT));
  TextView hint=new TextView(this);
  hint.setTextSize(14);
  hint.setText(R.string.launcher_icon_hint);
  layout.addView(hint);
  monochromeSetting=new File(getExternalMediaDirs()[0],"widget-monochrome");
  monochrome=new Button(this);
  monochrome.setOnClickListener(view->setMonochrome(!isMonochrome()));
  layout.addView(monochrome,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,ViewGroup.LayoutParams.WRAP_CONTENT));
  TextView monochromeHint=new TextView(this);
  monochromeHint.setTextSize(14);
  monochromeHint.setText(R.string.widget_monochrome_hint);
  layout.addView(monochromeHint);
  badgeSetting=new File(getExternalMediaDirs()[0],"badge-monochrome");
  badges=new Button(this);
  badges.setOnClickListener(view->setBadgeMonochrome(!isBadgeMonochrome()));
  layout.addView(badges,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,ViewGroup.LayoutParams.WRAP_CONTENT));
  TextView badgeHint=new TextView(this);
  badgeHint.setTextSize(14);
  badgeHint.setText(R.string.badge_monochrome_hint);
  layout.addView(badgeHint);
  tilt=new Button(this);
  tilt.setOnClickListener(view->{TiltSettings.store(this,!TiltSettings.enabled(this),TiltSettings.level(this));updateTilt();});
  layout.addView(tilt,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,ViewGroup.LayoutParams.WRAP_CONTENT));
  tiltLevel=new Button(this);
  tiltLevel.setOnClickListener(view->{TiltSettings.store(this,TiltSettings.enabled(this),(TiltSettings.level(this)+1)%TiltSettings.LEVELS);updateTilt();});
  layout.addView(tiltLevel,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,ViewGroup.LayoutParams.WRAP_CONTENT));
  TextView tiltHint=new TextView(this);
  tiltHint.setTextSize(14);
  tiltHint.setText(R.string.wallpaper_tilt_hint);
  layout.addView(tiltHint);
  ScrollView scroll=new ScrollView(this);
  scroll.addView(layout);
  scroll.setOnApplyWindowInsetsListener((view,insets)->{
   android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
   layout.setPadding(pad+bars.left,pad+bars.top,pad+bars.right,pad+bars.bottom);
   return insets;
  });
  setContentView(scroll);
  updateToggle();
  updateMonochrome();
  updateBadges();
  updateTilt();
 }
 private boolean isBadgeMonochrome() {
  try {
   return "1".equals(new String(Files.readAllBytes(badgeSetting.toPath()),StandardCharsets.US_ASCII).trim());
  } catch (IOException e) {
   return false;
  }
 }
 private void setBadgeMonochrome(boolean enabled) {
  try (FileOutputStream out=new FileOutputStream(badgeSetting)) {
   out.write(enabled?'1':'0');
  } catch (IOException e) {
   badges.setText(getString(R.string.settings_write_error,e.getMessage()));
   return;
  }
  updateBadges();
 }
 private void updateBadges() {
  badges.setText(isBadgeMonochrome()?R.string.badge_monochrome_on:R.string.badge_monochrome_off);
 }
 private String versionName() {
  try {
   return getPackageManager().getPackageInfo(getPackageName(),0).versionName;
  } catch (PackageManager.NameNotFoundException e) {
   return "";
  }
 }
 private void updateTilt() {
  tilt.setText(TiltSettings.enabled(this)?R.string.wallpaper_tilt_on:R.string.wallpaper_tilt_off);
  tiltLevel.setText(getString(R.string.wallpaper_tilt_level,getResources().getStringArray(R.array.wallpaper_tilt_levels)[TiltSettings.level(this)]));
  tiltLevel.setEnabled(TiltSettings.enabled(this));
 }
 private boolean isMonochrome() {
  try {
   return !"0".equals(new String(Files.readAllBytes(monochromeSetting.toPath()),StandardCharsets.US_ASCII).trim());
  } catch (IOException e) {
   return true;
  }
 }
 private void setMonochrome(boolean enabled) {
  try (FileOutputStream out=new FileOutputStream(monochromeSetting)) {
   out.write(enabled?'1':'0');
  } catch (IOException e) {
   monochrome.setText(getString(R.string.settings_write_error,e.getMessage()));
   return;
  }
  updateMonochrome();
 }
 private void updateMonochrome() {
  monochrome.setText(isMonochrome()?R.string.widget_monochrome_on:R.string.widget_monochrome_off);
 }
 private boolean isLauncherHidden() {
  int state=getPackageManager().getComponentEnabledSetting(launcherAlias);
  return state==PackageManager.COMPONENT_ENABLED_STATE_DISABLED||state==PackageManager.COMPONENT_ENABLED_STATE_DISABLED_USER||state==PackageManager.COMPONENT_ENABLED_STATE_DISABLED_UNTIL_USED;
 }
 private void setLauncherHidden(boolean hidden) {
  getPackageManager().setComponentEnabledSetting(launcherAlias,hidden?PackageManager.COMPONENT_ENABLED_STATE_DISABLED:PackageManager.COMPONENT_ENABLED_STATE_ENABLED,PackageManager.DONT_KILL_APP);
  updateToggle();
 }
 private void updateToggle() {
  toggle.setText(isLauncherHidden()?R.string.launcher_icon_show:R.string.launcher_icon_hide);
 }
}

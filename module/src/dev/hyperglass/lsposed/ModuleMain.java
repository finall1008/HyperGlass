package dev.hyperglass.lsposed;
import io.github.libxposed.api.XposedModule;
public final class ModuleMain extends XposedModule {
 @Override public void onModuleLoaded(ModuleLoadedParam param) {}
 @Override public void onSystemServerStarting(SystemServerStartingParam param) {
  WallpaperTilt.install(this,param.getClassLoader());
 }
}

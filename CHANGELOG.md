# HyperGlass 1.0.34

- 适配系统桌面 8.01.03.1675，修复大文件夹预览图标玻璃材质丢失及通知角标单色失效回退为红色的问题。
- 彻底重构大文件夹预览玻璃与 SF 捕获的耦合关系及定位方式：
  - 将静态预览玻璃（`HG_PREVIEW_GLASS`）、大图标玻璃（`HG_LARGE_ICON_GLASS`）及横屏回落玻璃（`HG_STRETCHED_ICON_GLASS`）与 SF 快照管线（功能组 `2`）解耦，引擎或 SF 捕获停用时不再连带停用静态玻璃，仅自动关闭 SF 捕获回退与 2×2 SF 动画路由。
  - `FolderPreviewIcon._buildIconItem` 改为以 `IconDisableFilter.buildDisableIcon`（默认路径）和 `PairUtils.buildPairIconWidget` → `BadgeIconMixin.buildBadgeIcon`（可选 Pair 路径）的语义调用汇聚点动态适配输入/输出寄存器、真实 Dart 安全点与原指令重放；Pair 分支改动仅跳过 Pair 路径，不再拖垮普通大文件夹预览玻璃。
- 重构通知角标单色适配（功能组 `32`），改为直接语义挂载 `_MessageBoxPainter.getColorPaint`（校验 `Paint.color=` 的 `Paint._data` 布局，归一化 RGB 浮点为白色同时保留 `1-a` 透明度）与 `_MessageBoxPainter._drawText`（校验 `Color.withAlpha` 48 字节 TLAB 分配与 `TextStyle.getTextStyle` 字段偏移，在 TLAB 新建保留 alpha 与 `colorSpace` 的黑色 `Color` 并遵守分代/增量写屏障，不修改共享常量 `Colors.white`），彻底脱离 `MessageDecorationBox` 是否为 `StatefulWidget` 的实现变化。
- 补充 `preview-1675-layout`、`preview-pair-skipped`、`preview-join-invalid`、`badge-stateful`、`badge-paint-layout` 回归夹具与 Unicorn ARM64 执行测试，并将 `preview-patch-renamed` 转为可迁移样本。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.33

- 适配系统桌面 8.01.03.1052，修复返回桌面动画过程中图标玻璃背板丢失，以及大文件夹内图标缺少玻璃背板的问题。
- 改进 `SfAnimDelegate.isSfEligibleIcon` 自动适配，收敛类范围与 legacy 标志检查的匹配核心，不再绑定前后栈槽溢出、附加开关判断与分支跳转距离；`BranchDestination` 允许在目标入口跳过 Dart 帧槽读回指令后再校验序列，并补充 `sf-eligible-spilled` 回归测试样本。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.32

- 适配系统桌面 8.01.03.1383，修复部分 Android 和 MAML 小组件失去玻璃效果或单色显示的问题。
- 修复应用返回桌面时图标玻璃背板消失，以及大文件夹预览中图标缺少独立玻璃背板的问题。
- 修复天气动态图标在桌面和长按菜单中云层、度数符号仍带颜色的问题，保留实时温度和云层明暗。
- 改进自动适配，沿调用关系识别拆分后的文字绘制、匿名小组件容器、共享图标控制器和桌面滚动信号。新增函数拆分、符号变化和栈槽校验回归测试。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.31

- 修复开启壁纸倾斜并使用动态壁纸时，解锁退出锁屏瞬间壁纸先缩回原始尺寸再重新放大的跳变问题：
  - 部分动态壁纸引擎关闭了窗口管理器缩放（`mShouldScaleWallpaper == false`），但 HyperOS 在亮屏和解锁交接阶段仍按 `mWallpaperZoomOut` 对应比例（约 `1.05×`）直接缩放其 Surface。此前解锁后统一从 `1.00×` 起步淡入倾斜余量，导致无论桌面与锁屏共用还是分离动态壁纸，均在锁屏退出帧单帧回缩后再放大。
  - 在 `WallpaperTilt` 中读取 `mShouldScaleWallpaper`、`mWallpaperZoomOut` 与 `mMinWallpaperScale`/`mMaxWallpaperScale`，解锁淡入阶段对未由窗口管理器缩放的动态壁纸从当前系统亮屏缩放平滑插值过渡到桌面余量，其余壁纸保持原有淡入；同步补充 `test_tilt` 三档强度回归测试。

覆盖安装后重启手机。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.30

- 修复横屏应用返回桌面动画过程中图标玻璃背板丢失、落位后才闪现的问题：
  - 横屏返回时 `SfAnimDelegate.canUseSfMode` 因 `rotationEnabled=true` 且系统桌面关闭了 SF 旋转动画而回退到 Flutter Hero 路径（`AppIconLaunchWrapper` → `AppIconFillHelper.buildExtendLayout` → `_StretchedIconLayerState.build`），普通应用图标直接通过 `CustomPaint` 绘制无背板的缓存单色前景位图。
  - 新增独立功能组 `HG_STRETCHED_ICON_GLASS`（1024，依赖 `HG_PREVIEW_GLASS`），在 `_StretchedIconLayerState.build` 的 `CustomPaint` 构造完成点复用 `ShortcutIconWidget.buildDesktopIcon` 的玻璃 `Stack` 与 `ShortCutCommonWidgetMixin.buildBackground`，并通过 `_AnimatedIndicatorWrapperState.build` 的 `Opacity` 分配 safepoint 随动画透明度渐变，同时跳过小组件、未开启遮罩的大图标及零/NaN 透明度帧。
  - 扩展 `BorderRadius` 圆角识别逻辑，按四个非空 `Radius` 字段同类型 ID 校验，兼容 `AppIconLaunchWrapper` 逐角构造的 `BorderRadius.only` 与统一的 `BorderRadius.circular`；同步补充 `stretched-icon-layout` 隔离夹具及 Unicorn ARM64 回归测试。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.29

- 修复系统更新（如 `OS4.0.100.1.XFRCNXM`）升级 `libhyper_os_flutter.so` 后，引擎适配停用（`ready=0`）导致返回桌面动画过程中图标玻璃背板丢失的问题：
  - 新版引擎为 `impeller::MiGlassCache::TryGet` 末尾新增了 `bool` 参数，且 `impeller::MiGlassContents` 的 `screen_matrix` 成员由 `+0x188` 移至对齐的 `+0x190`（编译器合并为直接 `ldp`），触发精确符号与源偏移硬约束失败，连带停用了整个 SF 快照与原生材质管线（功能组 `2`）。
  - 为 `ElfImage` 与 `Anchor::SymbolEntry` 新增严格前缀 + `x5..x7` 尾加值传递标量整数参数匹配，仅对 `MiGlassCache::TryGet` 与 `TryGetTinted` 两处缓存拦截 Hook 启用并在 `material.cpp` 完整透传 `x5..x7`（拒绝指针/引用/非标量或栈溢出参数，其余主动调用及满寄存器符号仍强制完整签名匹配）。
  - 移除对 `MiGlassContents + 0x188` 源偏移的冗余约束，改为在 `material_frame_info()` 中直接验证 `MiGlassContents::Render` 两条 F16 路径均向 `FrameInfo + 0x40..+0x80` 写入 64 字节屏幕矩阵并以 `192` 字节提交给 `BindFrameInfo`；同步补充离线正反回归夹具（`engine-glass-evolved`、`engine-try-get-non-scalar`、`frame-info-matrix-offset`）与 `test_material` 寄存器透传校验。
- 新增应用设置页与模块描述的英文界面本地化。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.28

- 修复系统壁纸服务（如 `com.miui.miwallpaper`）重启或重建壁纸窗口后，壁纸倾斜永久失效、必须重启手机才恢复的问题：
  - `WallpaperTilt` 追踪曾进入 `setWallpaperOffset` 的壁纸 `WindowState`；壁纸进程重启后，旧窗口在被 GC 回收前可能仍停留在追踪集合中且 `mSurfaceControl` 已释放置空。在返回桌面触发 `reassert()` 时，`WindowState.updateScaleIfNeeded()` 直接将空 `SurfaceControl` 传入 `SurfaceControl.Transaction.setMatrix` 抛出 `NullPointerException`，导致异常捕获逻辑将 `stopped` 置为 `true` 并注销传感器。
  - 在 `setWallpaperOffset` Hook 中跳过已移除窗口，并在 `reassert()` 执行前（持有 `mGlobalLock`）校验 `WindowState.mRemoved` 与 `mSurfaceControl.isValid()`：已移除窗口即时移出追踪集合，无有效 surface 的过渡窗口安全跳过不触发异常；同步补充 `test_tilt` 回归测试。

覆盖安装后重启手机。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.27

- 修复关闭「小组件单色」后每次重启手机仍恢复为单色、需要再手动重启一次桌面才生效的问题（#3）：
  - 冷开机时系统桌面启动早于外部共享存储挂载，`widget_monochrome()` 首次读取失败后会直接采用默认值 `1`（开启）并永久缓存，不再重试。
  - 将「小组件单色」与「通知角标单色」统一到同一设置读取逻辑：冷启读取失败（如 `ENOENT` / `EACCES`）或文件尚未写完（`EOF`）时保持待决状态并后台重试，仅在读取到明确配置或共享存储可见且配置文件不存在时落定默认值；同步补充冷启待决、同进程恢复及双开关并发待决的原生回归测试。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.26

- 修复经由最近任务（Recents）打开或切回应用后再上滑返回桌面时，返回动画全程图标玻璃材质丢失、落地后才重新出现的问题：
  - 从最近任务进入应用时，`FolmeAnimationDriver` 会保留 `sourceRoute='/recents'`；随后返回桌面（`AnimType.CLOSE_TO_HOME`）时，`SfAnimDelegate.canUseSfMode` 会在动画类型判定前因来源路由为最近任务而直接拒绝 SF 动画并回退到本地 Hero 模式，使 `StretchedIconLayer` 直接绘制不含玻璃底板的缓存原始位图。
  - 在 `SfAnimDelegate.canUseSfMode` 中将最近任务来源的前置拒绝分支改为直通后续 `OPEN_FROM_HOME || CLOSE_TO_HOME` 动画类型判定（按控制流锚点自动适配不同桌面版本）：从最近任务打开应用（`OPEN_FROM_RECENTS`）仍维持原有卡片展开动画，返回桌面（`CLOSE_TO_HOME`）则保留 SF 窗口与完整玻璃图标捕获；同步补充 ARM64 重定位执行回归测试。
- 放开视觉验收脚本 `validation/visual/capture.py` 对基线与当前安装桌面版本的硬性拦截，改为在报告中记录两端版本并继续执行跨版本自动适配回放。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.25

- 增强 Dart 桌面代码的自动适配能力，修复新版系统桌面（如 `8.01.03.1029`）编译优化与方法重构后图标全部回退彩色、过渡快照与大图标玻璃停用的问题：
  - `IconRenderer.renderThemed` 改为以唯一的 `ImageFilterGroup.processAll` 调用为锚，按控制流与参数装载语义推导空滤镜守卫与续接点（`CallGuard` / `CallResume`），同时兼容 Dart 编译器对 `isNotEmpty` 的内联与非内联形态。
  - `NamedCall` 支持全可执行段唯一命名调用定位；关闭捕获作用域（`scope_close`）不再绑定到相邻命名符号，在其前插入新方法（如 `SfAnimStrategy.dispose`）时仍准确命中 `SfWindowAnimImplementor.prepareIconLayers` 返回点。
  - 扩展 `OperandSequence` 的调用链回退至函数本体一层直接调用的跨类辅助方法（优先于同类私有方法扫描），并以寄存器关系掩码校验大图标 `Radius` / `BorderRadius` / `ClipRRect` 字段偏移，适配裁剪构建外提到 `BigIconDesktopStyle.clipShape` 且寄存器重分配的场景；同步补充对应的离线可迁移与隔离失败夹具。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.24

- 修复开启壁纸倾斜并单手握持返回桌面时，返回动画途中及完成后玻璃背板与壁纸跳变的问题：
  - 离开桌面进入应用时不再在后台把壁纸偏移衰减归零，而是保持离开桌面时的偏移并按原超时注销传感器，使返回动画落位时真实壁纸与桌面缓存的玻璃材质背景一致；锁屏、屏幕方向变化或关闭开关时仍清零偏移。
  - 同步竖屏偏移到窗口状态的 `mPortraitXOffset / mPortraitYOffset / mPortraitWallpaperScale`。HyperOS 的 `setPortraitWallpaperOffset` 会丢弃负向 `dy`，导致 `MiuiWallpaperSurfaceAnimation` 在返回动画期间使用过时的壁纸偏移并在动画结束 `reassert` 时单帧跳变；同步后动画全程与落位终点一致。
  - 过渡冻结扩展到 `TransitionController.isCollecting()` 并在过渡与缩放动画结束后保留 250ms 落位缓冲；冻结与缓冲期间实时对齐机身参考姿态，丢弃单手返回手势积累的角度偏差，解冻后从保留偏移平滑接续而不朝手势方向回扯。

覆盖安装后重启手机。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.23

- 增强 Dart 桌面代码的自动适配能力，修复新版系统桌面（如 `8.01.03.338`）重构大文件夹预览、大图标与返回动画路径后，图标返回途中丢失玻璃背板、大文件夹外层预览无玻璃、主题大图标未处理以及小组件返回跳变的问题。当桌面将方法内逻辑拆入闭包调用或同类私有辅助方法（`ClassName._*`）时，定位与回捕分析先沿直接调用链追踪，找不到时再回退扫描同类私有辅助方法。
- 取消 `preview_glass` 适配器对栈帧槽位偏移的硬编码。预览上下文与层捕获中的栈槽访问改为通用动态重定位（kind 11），按当前二进制自动推导并回填偏移，并用 `SameOwner` 校验确认相关锚点归属同一函数体，不再因桌面增删局部变量导致槽位偏移变化而停用整组功能。
- 通用化 SF 返回边界回捕的栈帧读写解码，同时支持近偏移（`ldur`/`stur`）与远偏移（`mov x17, #-imm` + `ldr`/`str`）形态、12/16 字节入口补丁以及任意非接收者寄存器，并补充辅助方法拆分、近偏移返回和跨函数归属不匹配等离线回归夹具。
- 修复大文件夹内动态图标打开应用再返回时，返回途中玻璃背板与高光描边丢失，以及跨页翻页后返回桌面时背景视差跳变的问题：预览玻璃已挂载外层边界时，MAML 重绘键让出内层替换；翻页结束回到稳态桌面时仅清除滚动标记而不额外抬升场景代数，确保目标页首帧即可刷新壁纸背景采样。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.22

- 增强原生库与 Dart 代码的自动适配能力，修复部分 HyperOS 4 系统（如 `OS4.0.1.0.XPRCNXM`）重新编译 `libhyper_os_flutter.so` 后引擎解析失败、图标回退为彩色的问题。纯入口 Hook 点改为按精确符号入口直连，不再受函数体指令重排影响；只读约束与非 Hook 调用边在函数参数变化时支持按 C++ 限定名路径匹配，Hook 目标仍强制校验完整签名。
- 补全原生代码的数据流重命名与指令解码。按函数序言动态判断是否建立栈帧指针，未建立帧指针的函数中 `x29` 可随编译器重新分配正常匹配；原生只读锚点窗口放开无关栈槽偏移，补齐 `ldp`/`stp` 偏移解码及 `ldar`/`stlr`/原子指令、`fcsel`、`umov`/`smov` 等 ARM64 寄存器角色，构建期使用 Capstone 全量审计。同一函数内重复内联的同类结构在所有候选偏移一致时采信共同值，冲突或跨符号歧义仍直接停用。
- 扩展引擎虚表槽与数据流推导范围。除 `Context` 外，`BlitPass::ConvertTextureToShaderRead` 与 `BlitPass::EncodeCommands` 虚表槽同样从当前 ELF 动态解码；`material_frame_info` 与 `locate_overlay_tracker` 改用基本块内数据流追踪，取消固定指令距离和寄存器假设。
- 修复圆形等异形 MAML 小组件（如 2×2 圆形日历）被改成圆角方形卡片的问题。识别 `<Widget>` 的 `specialShapeWidget="1"` / `disableCutRoundCorner="true"` 标记，保留原有 `<ViewOutlineProvider>` 轮廓并沿用其 `radius` 作为玻璃描边半径；未提供轮廓定义的异形小组件跳过重写、保持系统原样。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.21

- 自动适配改为按数据流定位重新编译后的代码。同一段 Dart 或引擎代码在新版本里常常只是换了寄存器、前后多了或少了几条指令，原先要求窗口内寄存器完全一致，任何一处重新分配都会停用整组功能。现在在严格匹配找不到时，允许按数据流一致地重命名寄存器并容忍少量插入删除，只接受明显优于其他位置的唯一结果，并且只在所属函数内查找。补丁点、续接点等适配器依赖固定寄存器的位置，要求锚点处所有值仍在原寄存器；只用于读取偏移的位置可以自由重命名，但栈槽仍需一致。每个锚点在生成规则时都做一次"删除真实位置"测试，删除后仍会得到其他唯一结果的锚点不使用这项放宽，宁可停用也不误定位。
- 适配器不伪造其栈帧的函数不再要求栈帧大小一致，只校验参数写入的栈槽。
- 主题大图标的玻璃与 SF 捕获路由拆成独立功能组，依赖文件夹预览玻璃。桌面重写大图标代码时只停用大图标，文件夹预览玻璃照常工作。大图标玻璃改为按 `buildDesktopIcon` 对 `_buildLargeIconSized` 的唯一调用定位。
- 在旧桌面 9239、9226 上，文件夹预览玻璃从停用变为可用；参考桌面 308 和 311 上生成的补丁与适配器字节不变。完整功能值从 503 变为 1015，设备日志中的 `APPLIED features` 相应从 511 变为 1023。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.20

- 修复 HyperOS OS4.0.36 等新系统上 MAML 小组件（天气、时钟等卡片）不再变成玻璃、显示原本不透明背景的问题。新系统重新编译了 MAML 库，Rust 符号名里代表编译批次的 crate 哈希变了，原定位规则按完整符号名精确匹配，找不到 MAML DOM 解析函数，整组被停用。现在比较 Rust 符号时忽略 crate 哈希，只比较函数路径。同时新库把解析函数入口之后的参数移动外提到了单独的辅助函数，栈帧大小也不同；入口 hook 只重放帧建立和寄存器保存两条指令，定位窗口相应收窄到这三条入口指令，不再要求后续无关指令一致。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.19

- 修复开启壁纸倾斜后抬起亮屏、解锁时壁纸突然放大一下的问题。亮屏时壁纸应用自己直接改壁纸窗口的图层矩阵，从 1.0 放大到 1.05，这段动画不经过系统框架，不带倾斜所需的边缘余量；动画结束后窗口管理器写入带余量的缩放，壁纸单帧放大约 5%。锁屏本来不倾斜，现在锁屏时不加余量，系统写入与亮屏动画终点一致；解锁回到桌面后余量随倾斜一起约 0.25 秒淡入。从应用和最近任务返回桌面时余量保持不变。

覆盖安装后重启手机。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.18

- 修复开启壁纸倾斜后从多任务返回桌面时壁纸抽搐的问题。多任务在桌面窗口内打开，进出时没有窗口过渡，只有 HyperOS 自身的壁纸缩放动画逐帧直接写入壁纸图层；1.0.17 在动画期间仍按机身姿态经窗口管理器更新壁纸，窗口管理器使用动画终点的缩放，两边交替写入，壁纸在两档缩放之间来回跳。现在该动画进行期间冻结倾斜，结束后壁纸平滑追上当前姿态，不再瞬间跳到新位置。

覆盖安装后重启手机。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.17

- 新增壁纸倾斜：桌面壁纸随机身倾斜平移，机身静止约 2 秒后回中。系统框架内读取游戏旋转矢量传感器，只在桌面是壁纸目标时注册；倾斜量叠加到窗口管理器的壁纸偏移和缩放上，静态、超级、视频和第三方动态壁纸一致移动，桌面玻璃取样跟随实际壁纸位置。离开桌面时偏移淡出，应用打开、返回和最近任务等过渡期间冻结。只作用于主屏，背屏不受影响。
- 开启时壁纸保持固定的边缘余量缩放（标准档约 5.5%），HyperOS 自身的壁纸缩放动画同样叠加这一余量，从应用返回和解锁后不出现缩放跳变。
- 模块设置页新增壁纸倾斜开关和弱、标准、强三档幅度，默认开启、标准档，修改后立即生效。设置页内容避开状态栏和手势条，版本号读取实际安装版本。

覆盖安装后在 LSPosed / Vector 中为模块额外勾选系统框架作用域，然后重启手机。作用域为系统桌面和系统框架，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.16

- 修复纵向 1×2 主题大图标从应用返回桌面时飞回的图标没有玻璃底板的问题。系统的 SF 图标动画资格检查先比较横向跨度、再比较纵向跨度，1.0.15 只让横向跨度不为 1 的大图标继续走大图标检查，横向跨度为 1、纵向为 2 的大图标仍被判为不符合，退回不带玻璃的 Flutter 飞行。现在两项跨度检查共用的拒绝出口都转入原有的异形大图标检查。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.15

- 主题商店的应用大图标（1×2、2×1、2×2）加上单色前景和玻璃底板。大图标由 `MamlIconsHelper.getLargeIconImage` 直接读取主题资源，不经过普通图标的样式处理，桌面组件也不构建图标底板，原先显示为主题原图。现在大图标解码后在原有的最后一次等待处送入同一前景归一化，按图片自身尺寸处理，不缩放到单格图标大小；处理器从 `processAll` 栈帧读取图片宽高，支持长方形图片，大图标不叠加单格图标的浅色平底和圆角裁剪。玻璃底板沿桌面图标组装底板与图标的原有代码路径构建，放在大图标尺寸框内，圆角取自系统为大图标解析的裁剪圆角。
- 修复从大图标打开应用再返回时，飞回的图标没有玻璃、落地后才出现的问题。系统只对单格图标启用 SF 图标动画，大图标走 Flutter 飞行截图，截图中的玻璃没有背景。现在使用图标蒙版的大图标同样走 SF 捕获；不使用蒙版的异形大图标仍按系统原逻辑处理。
- 大图标的前景、玻璃与动画与文件夹预览玻璃同组，依赖图标样式和 SF 捕获两组；任一组在旧版桌面上无法定位时整组停用，不影响其他功能。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.14

- 文件夹展开后的图标加上与桌面图标相同的玻璃底板。桌面图标的玻璃来自放置文件夹时的背景层，系统对位于文件夹内的图标跳过这一层，展开的文件夹里因此只剩单色前景和图标自带的浅色平底。现在文件夹内的图标同样构建这层玻璃。
- 桌面文件夹缩略图中的预览图标（普通文件夹和大文件夹的大小预览）加上玻璃底板。预览图标原本不经过桌面图标的底板构建；适配器按桌面图标组装玻璃底板与图标的原有代码路径，为预览图标生成同一底板，圆角按预览尺寸计算，与桌面图标比例一致。该功能单独成组，在定位不到的旧版桌面上只停用这一项。
- 修复大文件夹翻页过程中和停止后，预览图标背景与静止时不一致的问题。桌面翻到另一页再翻回时，会把文件夹缩略图换成静态截图，截图里的玻璃底板与实时绘制的不同。现在工作区滚动时保留实时预览。
- 修复从文件夹预览图标打开应用再返回桌面时，只有图标前景飞回、玻璃底板在动画结束后才出现的问题。SF 返回动画按图标控制器的捕获 GlobalKey 截取图标边界；预览图标没有这个边界，原先退回只有前景的图标图片。现在预览图标的边界带有一个按控制器区分的 `GlobalObjectKey`，与桌面和展开文件夹中图标的捕获 key 互不干扰；控制器自己的边界未挂载时，截图改取这个预览边界。该 key 在构建时从线程的内联分配区分配，不经过 safepoint，分配区不足时保持无 key。文件夹开合动画会构建预览的副本，已挂载的预览保留自己的边界和注册，副本各自构建。类头、字段偏移和分配指针都从当前 ELF 的分配桩、`hashCode` 与 `Element.mount` 推导，无法确认时预览不带 key，返回动画保持原样。
- 适配系统桌面 8.01.03.311。

# HyperGlass 1.0.13

- 修复部分机型（如 REDMI K Pad）从应用返回桌面的动画中图标失去玻璃材质的问题。这些机型系统的 Flutter 引擎在 `impeller::Context` 虚表中多一个虚函数，资源分配器与命令缓冲的槽位各后移 8 字节，原先按参考值校验后整组停用快照材质。现在由解析器从当前 ELF 的调用点解码这两个槽位交给 GPU 背景拷贝使用；指令形态不符时仍停用该组并记录原因。
- 修复平板 Dock 中应用图标空白的问题。平板 Dock 图标与桌面其他位置的同一应用图标共用图标控制器，两个已挂载的图标争用同一个捕获 GlobalKey，后挂载的一方会把边界从另一方取走。图标捕获边界现在只在同一图标内部按原逻辑移动；不同图标或飞行副本各自构建边界，已挂载图标的注册保持不变。
- 修复平板上点开应用、未完全展开就返回桌面时，飞行图标底板在动画中偏暗偏灰、落地后才变亮的问题。平板 Dock 是同一线程上的第二个 FlutterView，两个视图交替上报尺寸时，图标挂载位置记录会被反复清空，打断后的返回只能退回原生捕获并采样打开过程中的实时背景。现在按视图分别跟踪尺寸，仅在同一视图尺寸改变时清除该尺寸的记录。
- 修复平板上 MAML 小组件不做单色处理的问题。平板系统的 MAML 库给 `parse_dom` 序言里外提的寄存器保存片段编了不同的序号，原先按名称定位失败而停用整组。现在适配器沿当前 ELF 中 `parse_dom` 的那条调用找到该片段。
- 修复平板从 Dock 打开应用、完全打开后再返回时，飞行图标没有玻璃底板或底板颜色与 Dock 不一致的问题。应用在前台时，全局 Dock 窗口盖住桌面 Dock，引擎的 OverlayTrackerLayer 把桌面 Dock 标为不可见，返回快照因此画不出目标图标；现在仅在 HyperGlass 的快照渲染中照常绘制该子树，屏幕渲染和 Dock 追踪回调不变。返回快照换回打开时保存的背景纹理，改为按着色器槽位配对，不受返回时额外模糊阶段的影响；Dock 抬高后移动的玻璃按其静止位置采样桌面背景。
- 修复平板上通过横滑切换到某个应用后再返回桌面时，飞回 Dock 的图标是实心深色底板的问题。这类应用没有从图标打开过，返回时图标图层已被飞行占位替换，原先找不到打开时的位置记录就退回原生截图；现在改用桌面静止时记录的图层位置重建。Dock 抬高时，没有独立静止记录的玻璃（例如最近应用区重建后的图标）沿用其下方 Dock 玻璃条的静止偏移采样背景。
- 修复切换应用的动画尚未结束就返回桌面时，飞回的图标没有玻璃底板的问题。桌面在快速切换期间原本会放弃 SF 返回动画、改用 Flutter 飞行，其中的图标不带玻璃；现在快速切换后的返回同样使用 SF 窗口与图标动画。
- 修复平板从 Dock 打开应用后返回桌面时，飞行图标底板整体偏暗偏暖、落地后才恢复的问题。返回快照在应用仍在前台时渲染整个桌面，其中有静止桌面没有的全屏玻璃层，Dock 玻璃条还在使用应用前台时的模糊结果，两者都会透过图标的半透明底板。现在返回快照只绘制打开时静止桌面画过的玻璃，目标图标及其下方的玻璃改从固定的桌面背景重新计算。
- 修复手势较快或在应用中停留一会儿再返回时，飞回 Dock 的图标偶尔是实心深色底板的问题。快速手势松手时 Dock 已滑出屏幕，原先整屏快照定位失败就退回原生截图，现在按图标的挂载位置单独渲染。停留期间 Dart 回收可能移动图标图层，挂载记录改按图层的身份哈希匹配；横滑切换后重建的 Dock 图标没有挂载记录时，采用同列、同尺寸且仅被向下推出屏幕的挂载图标位置，候选不唯一时仍使用原生截图。
- 系统桌面冷启动时，在 Flutter 创建根 isolate 前等待 libapp 适配写入完成，避免 Dock 等早期构建的界面停留在未适配状态（此前 Dock 中可能出现彩色或混合样式的图标）。只在快照指向可适配的桌面代码时等待，最长 2 秒，超时按原流程继续并记录日志；平板上实测约 250–550 ms。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

# HyperGlass 1.0.12

- 修复应用返回桌面的动画尚未结束时点开另一个应用，前一个应用的图标在新应用打开期间消失的问题。图标捕获边界的 GlobalKey 只保留在桌面上的图标；Hero 飞行副本和 MultiFlyUnderlay 内容自行构建边界，不再从仍挂载的图标取走该边界，也不覆盖其注册。两处守卫按当前 ELF 的方法符号与指令定位 `Element._retakeInactiveElement` 和 `Element.mount`，无法定位时仅记录原因并保持原有行为。
- 新增快照导出的异常路径日志：返回快照未固定到桌面稳态材质，或导出时未在目标位置绘制玻璃底板时记录一行，便于定位返回动画中偶发的非玻璃底板。

覆盖安装模块后重新加载系统桌面。作用域为系统桌面，需要支持 HyperOS Runtime 的 LSPosed / Vector、Modern API 102 和 native API 2。

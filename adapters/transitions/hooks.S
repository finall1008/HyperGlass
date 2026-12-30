#include "capture_layout.h"

.section .limit_test,"ax"
.global limit_test
limit_test:
 mov x3,x29
 mov x8,#80
 adrp x9,scene_built
 add x9,x9,:lo12:scene_built
frame_loop:
 ldr x4,[x3,#8]
 ldr x5,[x3]
 cmp x4,x9
 b.eq found
 cmp x5,x3
 b.ls no
 sub x4,x5,x3
 cmp x4,#16,lsl #12
 b.hi no
 mov x3,x5
 subs x8,x8,#1
 b.ne frame_loop
 b no
found:
 ldr x4,[x5,#8]
 adrp x9,async_scene_return
 add x9,x9,:lo12:async_scene_return
 cmp x4,x9
 b.ne no
 ldr x5,[x5]
 // Only full_scene's marked SF export may alter ancestor rendering.
#ifdef HG_ADAPTIVE
 adrp x9,hg_capture_config
 ldrsw x4,[x9,:lo12:hg_capture_config+4*HG_CAPTURE_BOUNDS_SLOT]
 ldr x4,[x5,x4]
#else
 ldur x4,[x5,#-0x88]
#endif
 ldur x4,[x4,#7]
 mov x9,#0x4130000000000000 // META_BASE as a positive double.
 cmp x4,x9
 b.lo no
#ifdef HG_ADAPTIVE
 adrp x9,hg_capture_config
 ldrsw x6,[x9,:lo12:hg_capture_config+4*HG_CAPTURE_LAYER_SLOT]
 ldr x6,[x5,x6]
#else
 ldur x6,[x5,#-0x80]
#endif
 lsl x7,x28,#32
 mov x8,#80
layer_loop:
 cmp w6,w22
 b.eq no
 cmp x6,x0
 b.eq yes
 ldur w6,[x6,#0x1f]
 add x6,x6,x7
 subs x8,x8,#1
 b.ne layer_loop
no:
 mov x16,#0
 ret
yes:
 // Depth above the captured layer plus one; zero means off the capture path.
 mov x16,#81
 sub x16,x16,x8
 ret
.section .limit_hooks,"ax"
.global force_path,stop_after_path,refresh_path
force_path:
 bl limit_test
 cbz x16,force_replay
 add x17,x22,#0x20
 stur w17,[x0,#0x23]
force_replay:
 stur x0,[x29,#-0x18]
 b first_child_continue
stop_after_path:
 bl limit_test
 cbz x16,next_replay
 mov x2,x22
 b next_child_continue
next_replay:
 add x2,x2,x28,lsl #32
 b next_child_continue
refresh_path:
 mov x16,#6
 bl capture_bridge
 mov x15,x29
 ldp x29,x30,[x15],#16
 ret
.global capture_image_filter
capture_image_filter:
 mov x12,x30
 mov x0,x1
 bl limit_test
 mov x30,x12
 cbz x16,image_replay
 b image_filter_origin
image_replay:
 stp x29,x30,[x15,#-16]!
 b image_filter_continue
.global root_gateway,mark_floor,mark_ceil,result_gateway,bytes_gateway,clone_pack,clone_unpack
root_gateway:
 mov x16,#0
 bl capture_bridge
 ldr x4,[x27,#0x70]
 b push_transform_call
mark_floor:
 mov x16,#1
 bl capture_bridge
.global mark_floor_store
mark_floor_store:
 stur x0,[x29,#-0xa0]
 b mark_floor_continue
mark_ceil:
 mov x16,#1
 bl capture_bridge
.global mark_ceil_store
mark_ceil_store:
 stur x0,[x29,#-0x90]
 b mark_ceil_continue
result_gateway:
 mov x16,#2
 bl capture_bridge
 b result_continue
bytes_gateway:
 mov x16,#3
 bl capture_bridge
 mov x17,#-0x178
 b bytes_continue
clone_pack:
 mov x16,#4
 bl capture_bridge
 stur x2,[x29,#-0x10]
 b clone_pack_continue
clone_unpack:
 mov x16,#5
 bl capture_bridge
 stur x1,[x3,#0xf]
 b clone_unpack_continue
.section .text_color,"ax"
.global android_image_plate
android_image_plate:
 mov x12,x30
 mov x16,#8
 bl capture_bridge
 mov x30,x12
 cbz x16,android_image_original
 // Reuse the launcher's canonical empty placeholder. The resolver replays
 // both current pool-load instructions; no allocation or nullable result.
.global android_empty_widget
android_empty_widget:
 add x0,x27,#0x4f,lsl #12
 ldr x0,[x0,#0xfc0]
 ret
android_image_original:
 stp x29,x30,[x15,#-16]!
 b android_image_continue
.global android_text_inline,android_spanned_text,android_hint_text,maml_text_color,maml_filter_color
android_text_inline:
 // The existing frame boxes the Color at its original allocation PC.
 // Retain provider alpha, and normalize the foreground to white.
 orr w4,w4,#0xffffff
 stur x4,[x29,#-0x28]
 b android_text_continue
android_spanned_text:
 orr w3,w3,#0xffffff
 stur x3,[x29,#-0x28]
 b android_spanned_continue
android_hint_text:
 orr w0,w0,#0xffffff
 stur x0,[x29,#-0x58]
 b android_hint_continue
maml_text_color:
 fmov d0,#1.0
 stur d0,[x0,#0xf]
 stur d0,[x0,#0x17]
 stur d0,[x0,#0x1f]
 mov x4,x0
 b maml_text_continue
maml_filter_color:
 fmov d0,#1.0
 stur d0,[x0,#0xf]
 stur d0,[x0,#0x17]
 stur d0,[x0,#0x1f]
 mov x3,x0
 b maml_filter_continue
#ifdef HG_ADAPTIVE
.section .widget_spans,"ax"
.global span_direct
span_direct:
 orr w0,w0,#0xffffff
 stur x0,[x29,#-0x38]
 b span_direct_continue
.section .widget_wrap,"ax"
.global wrap_compound_widget,wrap_filter_dispatch,wrap_filter_resume
wrap_compound_widget:
 mov x0,x2
 // Enter the launcher's ColorFiltered factory with its original Dart frame
 // and child root. Both calls execute with their original return PCs.
 stp x29,x30,[x15,#-16]!
 mov x29,x15
 sub x15,x15,#0x18
 stur x0,[x29,#-8]
 stur x22,[x29,#-0x10]
 stur x22,[x29,#-0x18]
 mov x1,x22
 b wrap_factory_filter_call
wrap_filter_dispatch:
 cmp w1,w22
 b.eq wrap_filter_matrix
 b wrap_factory_set_state
wrap_filter_matrix:
 b wrap_grayscale_matrix
wrap_filter_resume:
 ldur x16,[x29,#-0x10]
 cmp w16,w22
 b.eq wrap_keep_filter
 mov x0,x16
 b wrap_factory_resume
wrap_keep_filter:
 stur x0,[x29,#-0x18]
 b wrap_factory_child
.section .widget_image_filter,"ax"
.global widget_image_filter
widget_image_filter:
 // _buildContent marks background-only widgets. Their Drawable already owns
 // the matrix. Keep the provider's normal outer filter getter on this path.
 ldur x16,[x29,#-0x10]
 ldur w16,[x16,#0x3b]
 tbz w16,#4,widget_image_filter_original
 b wrap_grayscale_matrix
widget_image_filter_original:
 br x17
#endif
.section .widget_helpers,"ax"
.global android_image_opacity
android_image_opacity:
 // _applyImageAlphaIfNeeded. Provider pictures (bitmap builders and Uri
 // drawables) show the glass through them at 0.6 of their own alpha via the
 // function's Opacity wrapper; the allocation and its return PC stay in the
 // original Dart frame. Resource drawables keep their alpha.
 ldr x17,[x29,#8]
 adrp x16,center_crop_alpha_return
 add x16,x16,:lo12:center_crop_alpha_return
 cmp x17,x16
 b.eq opacity_photo
 adrp x16,fit_scaled_alpha_return
 add x16,x16,:lo12:fit_scaled_alpha_return
 cmp x17,x16
 b.eq opacity_photo
 adrp x16,bitmap_size_alpha_return
 add x16,x16,:lo12:bitmap_size_alpha_return
 cmp x17,x16
 b.eq opacity_photo
 adrp x16,drawable_alpha_return
 add x16,x16,:lo12:drawable_alpha_return
 cmp x17,x16
 b.ne opacity_plain
 ldr x17,[x29]
 ldr x17,[x17,#8]
 adrp x16,future_drawable_return
 add x16,x16,:lo12:future_drawable_return
 cmp x17,x16
 b.eq opacity_photo
opacity_plain:
 cmp w0,w22
 b.ne opacity_value_replay
 b image_opacity_none
opacity_photo:
 mov x16,#0x3333
 movk x16,#0x3333,lsl #16
 movk x16,#0x3333,lsl #32
 movk x16,#0x3fe3,lsl #48
 fmov d1,x16
 cmp w0,w22
 b.eq opacity_store
 ldur d2,[x0,#7]
 fcmp d2,#0.0
 b.le opacity_value_replay
 b.vs opacity_value_replay
 fmul d1,d1,d2
opacity_store:
 stur d1,[x29,#-0x10]
 b image_opacity_wrap
opacity_value_replay:
 b image_opacity_value
.section .text_color,"ax"
.global android_background
android_background:
 // Hide container backgrounds only from the shared paint-building phase.
 // Padding and outline queries keep the original provider drawable.
 adrp x16,android_paint_begin
 add x16,x16,:lo12:android_paint_begin
 cmp x30,x16
 b.lo android_background_original
 adrp x16,android_paint_end
 add x16,x16,:lo12:android_paint_end
 cmp x30,x16
 b.hs android_background_original
 ldur x16,[x1,#-1]
 ubfx x16,x16,#12,#20
#ifdef HG_ADAPTIVE
 adrp x17,hg_capture_config
 ldr w17,[x17,:lo12:hg_capture_config+28]
#else
 mov x17,#0x21fa
#endif
 sub x16,x16,x17
#ifdef HG_ADAPTIVE
 adrp x17,hg_capture_config
 ldr w17,[x17,:lo12:hg_capture_config+32]
 cmp x16,x17
#else
 cmp x16,#13
#endif
 b.hi android_background_original
 mov x0,x22
 ret
android_background_original:
 ldur w2,[x1,#0xb]
 b android_background_continue
.section .source_tag,"ax"
.global source_controller_tag,source_tag_hero
source_controller_tag:
 // Resolve recommendation copies by their flight identity. Other containers
 // retain their canonical controller tags, which can omit the Hero prefix.
 b source_tag_hero
source_tag_canonical:
 mov x16,x30
 adrp x30,source_tag_return
 add x30,x30,:lo12:source_tag_return
 br x16
source_tag_hero:
 mov x17,#-0x130
 ldr x3,[x29,x17]
 mov x10,x0
.global source_tag_prefix
source_tag_prefix:
 // Replay the recommendation prefix selected by HeroTagResolver.getPrefix.
 add x0,x27,#0x1e,lsl #12
 ldr x0,[x0,#0x238]
 mov x16,x0
 mov x0,x10
 ldur w17,[x3,#7]
 add x17,x17,x28,lsl #32
 ldur w12,[x16,#7]
 ldur w13,[x17,#7]
 cmp w13,w12
 b.lo source_tag_canonical
 lsr w12,w12,#1
 cbz w12,source_tag_canonical
 add x16,x16,#15
 add x17,x17,#15
source_tag_compare:
 ldrb w13,[x16],#1
 ldrb w14,[x17],#1
 cmp w13,w14
 b.ne source_tag_canonical
 subs w12,w12,#1
 b.ne source_tag_compare
 adrp x30,source_tag_return
 add x30,x30,:lo12:source_tag_return
 // Match getcomponentNameString's frame and preserve its model/component roots.
 // Every allocating call and its return PC stays in the original Dart code.
 stp x29,x30,[x15,#-16]!
 mov x29,x15
 sub x15,x15,#0x20
 stur x1,[x29,#-0x18]
 stur x3,[x29,#-0x10]
 b source_tag_tail
.section .capture_root,"ax"
// Offscreen layers on the capture path would hide the wallpaper from the
// target's backdrop sampling (gesture return fades and tints the workspace).
.global capture_color_filter,capture_shader_mask,capture_opacity
capture_color_filter:
 adrp x17,color_filter_continue
 add x17,x17,:lo12:color_filter_continue
 b skip_on_path
capture_shader_mask:
 adrp x17,shader_mask_continue
 add x17,x17,:lo12:shader_mask_continue
skip_on_path:
 mov x12,x30
 mov x0,x1
 bl limit_test
 mov x30,x12
 cbz x16,skip_replay
 b draw_children
skip_replay:
 stp x29,x30,[x15,#-16]!
 br x17
capture_opacity:
 // Flags hold alpha compared with 255; on the path the offset-only branch is used.
 b.lt opacity_translucent
 b opacity_offset
opacity_translucent:
 mov x0,x3
 bl limit_test
 ldur x3,[x29,#-8]
 cbz x16,opacity_replay
 b opacity_offset
opacity_replay:
 b opacity_continue

.section .capture_root,"ax"
image_filter_origin:
 // Bypassing a translated ImageFilterLayer would drop its offset while the
 // exported crop still includes it. Keep the original push in that case.
 ldur w17,[x1,#0x4f]
 add x17,x17,x28,lsl #32
 ldur x16,[x17,#7]
 ldur x17,[x17,#15]
 orr x16,x16,x17
 lsl x16,x16,#1
 cbz x16,image_filter_draw
 b image_replay
image_filter_draw:
 b draw_children
.global capture_transform
capture_transform:
 mov x12,x30
 mov x0,x1
 bl limit_test
 mov x30,x12
 cbnz x16,transform_export
 // Learn the live viewport density before the first offscreen capture.
 ldur w17,[x1,#0x1f]
 cmp w17,w22
 b.ne transform_replay
 mov x16,#10
 bl capture_bridge
 mov x30,x12
 b transform_replay
transform_export:
 mov x16,#7
 bl capture_bridge
 mov x30,x12
 cbz x16,transform_replay
 b draw_children
transform_replay:
 stp x29,x30,[x15,#-16]!
 b transform_continue

#ifdef HG_ADAPTIVE
.section .maml_repaint,"ax"
// Replay the key decompression and select an attached boundary before the
// original GlobalKey lookup. Dart calls retain their original return PCs.
 mov x17,x0
 b maml_repaint
 mov x17,x2
maml_repaint:
 add x1,x1,x28,lsl #32
 str x30,[x15,#-16]!
 mov x16,#9
 bl capture_bridge
 ldr x30,[x15],#16
 ret
#endif

#ifdef HG_ADAPTIVE
.section .material_scene,"ax"
.global material_scene_signal
material_scene_signal:
 // Preserve the original sendSignal call's Dart return PC.
 str x30,[x15,#-16]!
 mov x16,#11
 bl capture_bridge
 ldr x30,[x15],#16
 b scene_signal_send

.section .material_scroll,"ax"
.global material_workspace_scroll
material_workspace_scroll:
 str x30,[x15,#-16]!
 mov x16,#12
 bl capture_bridge
 ldr x30,[x15],#16
 b material_scroll_target
.section .icon_retake,"ax"
.global icon_retake
icon_retake:
 // Element._retakeInactiveElement: x3 holds the key's element and x4 its
 // parent; FP-8 and FP-0x10 hold this and newWidget. A nonzero x16 keeps the
 // element in place and returns null from the Dart frame's own epilogue.
 str x30,[x15,#-16]!
 mov x16,#13
 bl capture_bridge
 ldr x30,[x15],#16
 cbnz x16,icon_retake_none
 stur x4,[x29,#-0x10]
 ret
icon_retake_none:
 mov x0,x22
 mov x15,x29
 ldp x29,x30,[x15],#16
 ret
.section .icon_register,"ax"
.global icon_register
icon_register:
 // Element.mount: flags hold the GlobalKey class-range test, x2 the key and
 // FP-8 the element. The registration call follows; its skip target is the
 // instruction after that call, 0x1c bytes past the return address.
 b.hi icon_register_skip
 str x30,[x15,#-16]!
 mov x16,#14
 bl capture_bridge
 ldr x30,[x15],#16
 cbnz x16,icon_register_skip
 ret
icon_register_skip:
 add x30,x30,#0x1c
 ret
#endif

.section .badge,"ax"
.global badge_text,badge_color_tag,badge_tlab_load,badge_tlab_store,badge_text_replay,badge_text_branch
.global badge_background,badge_bg_replay,badge_bg_addr,badge_bg_branch
// _MessageBoxPainter._drawText: x0 holds the freshly allocated TextStyle from
// TextStyle.copyWith. Allocate a fresh black Color in the thread's new-space
// TLAB, retaining alpha and colorSpace without mutating shared pool Colors.
badge_text:
 ldur w1,[x0,#0xb]
 cmp w1,w22
 b.eq badge_text_done
 tbz w1,#0,badge_text_done
 add x1,x1,x28,lsl #32
 ldur w2,[x1,#-1]
 ubfx w2,w2,#12,#20
badge_color_tag:
 movz x16,#0xd31c
 movk x16,#0x253,lsl #16
 ubfx w3,w16,#12,#20
 cmp w2,w3
 b.ne badge_text_done
 // Guard the generational write barrier before bumping TLAB top: only store
 // a new-space Color into a young TextStyle.
 ldurb w2,[x0,#-1]
 and w3,w16,#0xff
 and x2,x3,x2,lsr #2
 tst x2,x28,lsr #32
 b.ne badge_text_done
badge_tlab_load:
 ldp x2,x3,[x26,#0x60]
 add x17,x2,#0x30
 cmp x3,x17
 b.ls badge_text_done
badge_tlab_store:
 str x17,[x26,#0x60]
 str x16,[x2]
 add x2,x2,#1
 ldur x3,[x1,#7]
 stur x3,[x2,#7]
 stur xzr,[x2,#0xf]
 stur xzr,[x2,#0x17]
 stur xzr,[x2,#0x1f]
 ldur w3,[x1,#0x27]
 stur w3,[x2,#0x27]
 stur w22,[x2,#0x2b]
 stur w2,[x0,#0xb]
badge_text_done:
badge_text_replay:
 nop
 nop
badge_text_branch:
 nop
// _MessageBoxPainter.getColorPaint: Paint._data holds [style, r, g, b, 1-a].
// Replay the fill-style store and normalize RGB floats to white while keeping
// the alpha slot (1-a at -0x0c) untouched.
badge_background:
badge_bg_replay:
 str wzr,[x2,x4]
badge_bg_addr:
 add x16,x2,x4
 movz w17,#0x3f80,lsl #16
 stur w17,[x16,#-0x18]
 stur w17,[x16,#-0x14]
 stur w17,[x16,#-0x10]
badge_bg_branch:
 nop

.section .preview_glass,"ax"
.global preview_glass_pair,preview_glass_default,preview_background_resume,preview_stack_done,preview_radius,preview_boundary_ready,large_glass,large_stack_stored
.global preview_pair_in_move,preview_default_in_move,preview_default_out_move,preview_default_replay,preview_default_branch,preview_pair_out_move,preview_pair_replay,preview_pair_branch
.global preview_pair_return_slot,preview_default_return_slot
// Folder preview icons receive the desktop shortcut glass inside the icon's
// hero, so launch and return animations move the glass with the foreground.
// The adapter re-enters buildDesktopIcon's background-and-icon Stack with that
// function's frame layout, so buildBackground and every allocation return to
// original safepoints. The frame's caller PC is a _buildIconItem return PC
// whose stack map covers the slots used after the wrap; the shared desktop
// code compares it to select the preview continuation.
preview_glass_pair:
preview_pair_in_move:
 mov x0,x0
 ldr x30,preview_pair_return_slot
 b preview_glass_width
preview_glass_default:
preview_default_in_move:
 mov x0,x0
 ldr x30,preview_default_return_slot
 b preview_glass_width
preview_glass_width:
 // buildBackground keeps its receiver only in the closure context. Pass the
 // preview width box there; preview_radius sizes the corners from it.
.global preview_context_width
preview_context_width:
 mov x17,#-0x40
 ldr x16,[x29,x17]
 ldur w1,[x16,#0x17]
 add x1,x1,x28,lsl #32
preview_glass_frame:
 stp x29,x30,[x15,#-16]!
 mov x29,x15
 sub x15,x15,#0x20
 stur x0,[x29,#-8]
 stur x22,[x29,#-0x10]
 stur x22,[x29,#-0x18]
 stur x22,[x29,#-0x20]
 adrp x30,desktop_background_return
 add x30,x30,:lo12:desktop_background_return
 b desktop_build_background
// Theme large icons build their sized artwork without the shortcut Stack.
// Re-enter the same background-and-icon Stack; the caller PC is
// BigShortcutIconWidget's return from _buildLargeIconSized, whose stack map
// covers that frame here. The glass sits under the artwork inside that
// function's SizedBox: the frame's receiver slot holds the SizedBox, so the
// desktop code stores the Stack as its child with the original write barrier.
large_glass:
 // The background receiver sizes the glass corners. Masked artwork is clipped
 // by a ClipRRect whose BorderRadius holds the launcher's resolved large icon
 // radius in four identical Radius fields; pass it on. Unclipped artwork
 // passes the shorter of the SizedBox's boxed width and height.
 ldur w2,[x0,#0xb]
 add x2,x2,x28,lsl #32
 ldur w1,[x2,#0xf]
 add x1,x1,x28,lsl #32
 tbz w1,#0,large_glass_size
 ldur w17,[x1,#7]
 cmp w17,w22
 b.eq large_glass_size
 tbz w17,#0,large_glass_size
 ldur w3,[x1,#0xb]
 cmp w3,w17
 b.ne large_glass_size
 ldur w3,[x1,#0xf]
 cmp w3,w17
 b.ne large_glass_size
 ldur w3,[x1,#0x13]
 cmp w3,w17
 b.eq large_glass_frame
large_glass_size:
 ldur w1,[x0,#0xf]
 add x1,x1,x28,lsl #32
 ldur w16,[x0,#0x13]
 add x16,x16,x28,lsl #32
 ldur d0,[x1,#7]
 ldur d1,[x16,#7]
 fcmp d1,d0
 csel x1,x16,x1,mi
large_glass_frame:
 adrp x30,large_glass_return
 add x30,x30,:lo12:large_glass_return
 stp x29,x30,[x15,#-16]!
 mov x29,x15
 sub x15,x15,#0x20
 stur x0,[x29,#-0x10]
 ldur w16,[x0,#0xb]
 add x16,x16,x28,lsl #32
 stur x16,[x29,#-8]
 stur x22,[x29,#-0x18]
 stur x22,[x29,#-0x20]
 adrp x30,desktop_background_return
 add x30,x30,:lo12:desktop_background_return
 b desktop_build_background
large_stack_stored:
 ldr x16,[x29,#8]
 adrp x17,large_glass_return
 add x17,x17,:lo12:large_glass_return
 cmp x16,x17
 b.ne large_stack_replay
 mov x15,x29
 ldp x29,x30,[x15],#16
 b large_glass_continue
large_stack_replay:
 mov x1,x2
 b desktop_message_call
preview_background_resume:
 ldr x16,[x29,#8]
 adrp x17,large_glass_return
 add x17,x17,:lo12:large_glass_return
 cmp x16,x17
 b.eq preview_background_store
 ldr x17,preview_pair_return_slot
 cmp x16,x17
 b.eq preview_background_store
 ldr x17,preview_default_return_slot
 cmp x16,x17
 b.eq preview_background_store
 ldur x16,[x29,#-0x10]
 cmp w16,w22
 b.eq stretched_background_resume
 add x17,x22,#0x20
 cmp w16,w17
 b.ne desktop_background_replay
preview_background_store:
 stur x3,[x29,#-0x18]
 b desktop_stack_children
desktop_background_replay:
 ldur x0,[x29,#-0x10]
 b desktop_background_continue
preview_stack_done:
 ldr x16,[x29,#8]
 ldr x17,preview_pair_return_slot
 cmp x16,x17
 b.eq preview_stack_boundary
 ldr x17,preview_default_return_slot
 cmp x16,x17
 b.eq preview_stack_boundary
 ldur x16,[x29,#-0x10]
 add x17,x22,#0x20
 cmp w16,w17
 b.eq stretched_stack_done
 b desktop_stack_replay
preview_stack_boundary:
 // Wrap the glass Stack in the icon's capture boundary. Re-enter
 // _RepaintBoundaryAppBar.build at its allocation with that function's
 // one-slot frame and the same _buildIconItem caller PC.
 mov x15,x29
 ldp x29,x30,[x15],#16
 mov x30,x16
 stp x29,x30,[x15,#-16]!
 mov x29,x15
 sub x15,x15,#8
 stur x0,[x29,#-8]
 adrp x30,boundary_alloc_return
 add x30,x30,:lo12:boundary_alloc_return
 b repaint_boundary_new
preview_boundary_ready:
 // A new RepaintBoundary returned to _RepaintBoundaryAppBar.build. Preview
 // frames give it a preview key for their controller, which SF captures
 // resolve when the controller's own capture boundary is not mounted, and
 // continue in _buildIconItem; other callers replay.
 ldr x16,[x29,#8]
 ldr x17,preview_pair_return_slot
 cmp x16,x17
 b.eq preview_boundary_key
 ldr x17,preview_default_return_slot
 cmp x16,x17
 b.ne preview_boundary_replay
preview_boundary_key:
 ldur x1,[x29,#-8]
 stur w1,[x0,#0xb]
 // _buildIconItem keeps the item's controller in its closure context. The
 // runtime allocates the key from the thread's inline allocation space, so
 // no safepoint occurs; without one the boundary stays keyless.
 ldr x16,[x29]
.global preview_context_key
preview_context_key:
 mov x17,#-0x40
 ldr x17,[x16,x17]
 ldur w1,[x17,#0x1b]
 add x1,x1,x28,lsl #32
 mov x16,#15
 bl capture_bridge
 cbz x16,preview_boundary_done
 stur w16,[x0,#7]
preview_boundary_done:
 ldr x16,[x29,#8]
 mov x15,x29
 ldp x29,x30,[x15],#16
 ldr x17,preview_pair_return_slot
 cmp x16,x17
 b.eq preview_continue_pair
preview_default_out_move:
 mov x0,x0
preview_default_replay:
 nop
preview_default_branch:
 nop
preview_continue_pair:
preview_pair_out_move:
 mov x0,x0
preview_pair_replay:
 nop
preview_pair_branch:
 nop
preview_boundary_replay:
 ldur x1,[x29,#-8]
 b boundary_child_store
desktop_stack_replay:
 ldur x2,[x29,#-0x10]
 b desktop_stack_continue
preview_radius:
 // Background closure: a double receiver is the preview width. Compute the
 // corner radius for that size as the desktop icon does for its own size.
 // Both exits are tail calls that return to the closure's original PC.
 ldur x16,[x29,#-0x10]
 ldur w16,[x16,#0xb]
 add x16,x16,x28,lsl #32
 ldur w16,[x16,#0xf]
 add x16,x16,x28,lsl #32
 tbz w16,#0,preview_radius_original
 ldur w17,[x16,#-1]
 ubfx w17,w17,#12,#20
 cmp w17,#0x3e
 b.ne preview_radius_border
 ldur d0,[x16,#7]
 b folder_radius_by_size
preview_radius_border:
 // Large icons and stretched launch/return icons pass their BorderRadius:
 // four non-null Radius fields of the same class (either a shared Radius
 // from BorderRadius.circular or four distinct instances from BorderRadius.only).
 // Keep x1 intact for the fallback tail call to folder_radius_by_type.
 ldur w17,[x16,#7]
 cmp w17,w22
 b.eq preview_radius_original
 tbz w17,#0,preview_radius_original
 add x17,x17,x28,lsl #32
 ldur w2,[x17,#-1]
 ubfx w2,w2,#12,#20
 add x3,x16,#0xb
 add x4,x16,#0x17
preview_radius_loop:
 ldr w0,[x3],#4
 cmp w0,w22
 b.eq preview_radius_original
 tbz w0,#0,preview_radius_original
 add x0,x0,x28,lsl #32
 ldur w0,[x0,#-1]
 ubfx w0,w0,#12,#20
 cmp w0,w2
 b.ne preview_radius_original
 cmp x3,x4
 b.ne preview_radius_loop
 ldur d0,[x17,#7]
 ret
preview_radius_original:
 b folder_radius_by_type
.balign 8
preview_pair_return_slot:
 .quad 0
preview_default_return_slot:
 .quad 0

.section .preview_capture,"ax"
.global preview_capture_layers,preview_capture_window
preview_capture_layers:
 // SfAnimIconCapture: the controller's capture key has no element. A folder
 // preview boundary carries the controller's preview key; capture it the
 // same way, or keep the original image fallback.
 mov x17,#-0x18
 ldr x1,[x29,x17]
 mov x16,#16
 bl capture_bridge
 cbz x16,preview_layers_none
 mov x0,x16
 b layers_capture_found
preview_layers_none:
 mov x3,x22
 b layers_capture_none
preview_capture_window:
 mov x17,#-0x128
 ldr x1,[x29,x17]
 mov x16,#16
 bl capture_bridge
 cbz x16,preview_window_none
 mov x0,x16
 b window_capture_found
preview_window_none:
 mov x3,x22
 b window_capture_none

.section .stretched_glass,"ax"
.global stretched_glass,stretched_background_resume,stretched_stack_done,stretched_widget_type0,stretched_widget_type1
// Non-SF Hero flights (such as landscape-to-Home returns) draw cached
// monochrome foreground bitmaps through StretchedIconLayer's CustomPaint
// without the desktop shortcut glass. Re-enter buildDesktopIcon's Stack at
// CustomPaint's return safepoint and wrap the glass plate in Opacity via
// _AnimatedIndicatorWrapperState.build's allocation safepoint so glass fades
// and rounds with the flight while widgets and unmasked large icons stay stock.
stretched_glass:
 stur w0,[x1,#0x1f]
 ldur d0,[x29,#-0x48]
 fcmp d0,#0.0
 b.le stretched_glass_skip
 ldur x2,[x29,#-0x28]
 ldur w2,[x2,#0xf]
 add x2,x2,x28,lsl #32
 cmp w2,w22
 b.eq stretched_glass_skip
 ldur w3,[x2,#0xb]
 add x3,x3,x28,lsl #32
 cmp w3,w22
 b.eq stretched_glass_skip
 ldur w4,[x3,#0xb]
 add x4,x4,x28,lsl #32
 cmp w4,w22
 b.eq stretched_glass_skip
 ldur w4,[x4,#0x13]
 add x4,x4,x28,lsl #32
stretched_widget_type0:
 add x16,x27,#0x24,lsl #12
 ldr x16,[x16,#0xcc8]
 cmp w4,w16
 b.eq stretched_glass_skip
stretched_widget_type1:
 add x16,x27,#0x24,lsl #12
 ldr x16,[x16,#0xc10]
 cmp w4,w16
 b.eq stretched_glass_skip
 ldur w16,[x2,#0x23]
 add x17,x22,#0x20
 cmp w16,w17
 b.ne stretched_glass_radius
 ldur w16,[x2,#0x27]
 cmp w16,#2
 b.ne stretched_glass_skip
stretched_glass_radius:
 ldur w4,[x3,#0xf]
 add x4,x4,x28,lsl #32
 cmp w4,w22
 b.eq stretched_glass_skip
 tbz w4,#0,stretched_glass_skip
 ldur w17,[x4,#7]
 cmp w17,w22
 b.eq stretched_glass_skip
 tbz w17,#0,stretched_glass_skip
 add x17,x17,x28,lsl #32
 ldur w2,[x17,#-1]
 ubfx w2,w2,#12,#20
 add x5,x4,#0xb
 add x6,x4,#0x17
stretched_glass_radius_loop:
 ldr w16,[x5],#4
 cmp w16,w22
 b.eq stretched_glass_skip
 tbz w16,#0,stretched_glass_skip
 add x16,x16,x28,lsl #32
 ldur w16,[x16,#-1]
 ubfx w16,w16,#12,#20
 cmp w16,w2
 b.ne stretched_glass_skip
 cmp x5,x6
 b.ne stretched_glass_radius_loop
 mov x0,x1
 mov x1,x4
 adrp x30,stretched_glass_return
 add x30,x30,:lo12:stretched_glass_return
 stp x29,x30,[x15,#-16]!
 mov x29,x15
 sub x15,x15,#0x20
 stur x0,[x29,#-8]
 stur x22,[x29,#-0x10]
 stur x22,[x29,#-0x18]
 stur x22,[x29,#-0x20]
 adrp x30,desktop_background_return
 add x30,x30,:lo12:desktop_background_return
 b desktop_build_background
stretched_glass_skip:
 b stretched_glass_continue
stretched_background_resume:
 ldr x16,[x29]
 ldur d0,[x16,#-0x48]
 fmov d1,#1.0
 fmin d0,d0,d1
 add x16,x22,#0x20
 stur x16,[x29,#-0x10]
 adrp x30,desktop_background_return
 add x30,x30,:lo12:desktop_background_return
 stp x29,x30,[x15,#-16]!
 mov x29,x15
 sub x15,x15,#0x10
 stur x3,[x29,#-8]
 stur d0,[x29,#-0x10]
 adrp x30,opacity_alloc_return
 add x30,x30,:lo12:opacity_alloc_return
 b opacity_alloc
stretched_stack_done:
 mov x15,x29
 ldp x29,x30,[x15],#16
 mov x1,x0
 b stretched_glass_continue

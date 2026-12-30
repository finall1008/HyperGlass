import os
"""Execute the native resolver's relocated bytes against each target's Dart layout."""
from pathlib import Path
import json,math,struct,sys
from elftools.elf.elffile import ELFFile
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_CODE
import unicorn.arm64_const as R
from model import Image,branch_target,immediate
H=Path(__file__).resolve().parent;EX=H.parents[1]/'adapters'
# Shared synthetic Dart objects from the complete reference adapter suite.
fixture=(EX/'transitions/test_adapters.py').read_text().split('for fw,fh,floor in ')[0]
ns={'__file__':str(EX/'transitions/test_adapters.py')};exec(fixture,ns)
regs,heap,nil=ns['regs'],ns['heap'],ns['nil'];w,q,ds,qi,wi=(ns[x]for x in ['w','q','ds','qi','wi'])
e=ELFFile(open(EX/'transitions/capture.elf','rb'));symbols={s.name:s['st_value']for s in e.get_section_by_name('.symtab').iter_symbols()}
for planpath,imagepath in zip(sys.argv[1::2],sys.argv[2::2]):
 p=json.loads(Path(planpath).read_text());anchors=dict(p['anchors']);base=p['base'];shadow=p['shadow']
 def address(old):
  for source,at,data,group in p['adapters']:
   if source<=old<source+len(bytes.fromhex(data)):return at+old-source
  if old in anchors:return base+anchors[old]
  raise ValueError(hex(old))
 def setup():
  u=Uc(UC_ARCH_ARM64,UC_MODE_ARM);u.mem_map(0x200000,0x200000);u.mem_map(heap,0x40000)
  image=ELFFile(open(imagepath,'rb'))
  # Map one bounded original-image range; data comes from the original ELF.
  span=max(s['p_vaddr']+s['p_memsz']for s in image.iter_segments()if s['p_type']=='PT_LOAD')
  u.mem_map(base,(span+4095)&-4096)
  for s in image.iter_segments():
   if s['p_type']=='PT_LOAD':u.mem_write(base+s['p_vaddr'],s.data())
  mapped=set()
  for source,at,data,group in p['adapters']:
   raw=bytes.fromhex(data)
   for page in range(at&-4096,(at+len(raw)+4095)&-4096,4096):
    if page not in mapped:u.mem_map(page,4096);mapped.add(page)
   u.mem_write(at,raw)
  for at,data,group in p['patches']:u.mem_write(at,bytes.fromhex(data))
  for i,r in enumerate(regs):u.reg_write(r,0x90000+i*16)
  for reg,value in [(28,1),(22,nil),(15,0x2f0000),(29,0x2fa000),(27,0x300000)]:u.reg_write(regs[reg],value)
  u.reg_write(R.UC_ARM64_REG_SP,0x2ee000);q(u,0x300070,0x12345)
  return u
 target=Image(Path(imagepath))
 def icon_patch(owner,symbol):
  start,size,_=target.names[owner][0]
  gateway=address(symbols[symbol])
  sites=[at for at,raw,group in p['patches'] if group==2 and len(raw)==8
         and branch_target(int.from_bytes(bytes.fromhex(raw),'little'),at)==gateway]
  assert len(sites)==1,(Path(planpath).name,symbol,sites)
  site,=sites
  assert start<=site-base<start+size and wi(u,site)&0xfc000000==0x94000000
  return site,struct.unpack('<I',target.read(site-base,4))[0]
 u=setup()
 retake,spill=icon_patch('Element._retakeInactiveElement','icon_retake')
 mount,branch=icon_patch('Element.mount','icon_register')
 assert spill==0xf81f03a4 and branch&0xff00001f==0x54000008
 fp=u.reg_read(regs[29]);parent=heap+0x13001
 q(u,fp-0x10,nil);u.reg_write(regs[4],parent)
 u.emu_start(retake,retake+4,count=2000)
 assert u.reg_read(R.UC_ARM64_REG_PC)==retake+4 and qi(u,fp-0x10)==parent
 assert u.reg_read(regs[16])==0 and u.reg_read(regs[15])==0x2f0000
 for flags,taken in [(0x20000000,True),(0x60000000,False),(0x80000000,False)]:
  u=setup();u.reg_write(R.UC_ARM64_REG_NZCV,flags)
  resume=branch_target(branch,mount) if taken else mount+4
  u.emu_start(mount,resume,count=2000)
  assert u.reg_read(R.UC_ARM64_REG_PC)==resume and u.reg_read(R.UC_ARM64_REG_NZCV)==flags
  assert u.reg_read(regs[15])==0x2f0000
  if not taken:assert u.reg_read(regs[16])==0
 print('PASS icon GlobalKey bridges replay the parent spill and class-range branch:',Path(planpath).name,flush=True)
 if Path(planpath).stem not in ('reference','future','sf-helper-split','sf-near-return','preview-patch-renamed','preview-1675-layout','preview-pair-skipped','badge-stateful') and p['ready']!=2039:continue
 detector,size,_=target.names['SceneTransitionDetector.detectSceneTransition'][0]
 sender=target.names['SceneAnimationSignalManager.sendSignal'][0][0]
 gateway=address(symbols['material_scene_signal'])
 u=setup()
 call,=[at for at,raw,group in p['patches']
        if group==2 and detector<=at-base<detector+size and len(raw)==8
        and branch_target(int.from_bytes(bytes.fromhex(raw),'little'),at)==gateway]
 assert branch_target(struct.unpack('<I',target.read(call-base,4))[0],call-base)==sender
 signal,scene=heap+0x13001,heap+0x13101
 u.reg_write(regs[2],signal);u.reg_write(regs[3],scene)
 u.emu_start(call,base+sender,count=2000)
 assert u.reg_read(R.UC_ARM64_REG_PC)==base+sender and u.reg_read(regs[30])==call+4
 assert u.reg_read(regs[2])==signal and u.reg_read(regs[3])==scene and u.reg_read(regs[15])==0x2f0000
 print('PASS material scene bridge retains the original Dart call and signal:',Path(planpath).name,flush=True)
 scroll_target=target.names['MamlVisibilitySignals.setScrolling'][0][0]
 gateway=address(symbols['material_workspace_scroll'])
 refresh=target.names.get('WorkspaceGetxController.refreshPageTransition',[])
 if refresh:
  scroll_calls=[at for at,raw,group in p['patches']
                if group==2 and len(raw)==8
                and any(s<=at-base<s+sz for s,sz,_ in refresh)
                and branch_target(int.from_bytes(bytes.fromhex(raw),'little'),at)==gateway]
 else:
  workspace,workspace_end=target.extent(target.names['WorkspaceGetxController._folderClingController'][0])
  scroll_calls=[at for at,raw,group in p['patches']
                if group==2 and workspace<=at-base<workspace_end and len(raw)==8
                and branch_target(int.from_bytes(bytes.fromhex(raw),'little'),at)==gateway]
 call,=scroll_calls
 assert address(symbols['material_scroll_target'])==base+scroll_target
 assert branch_target(struct.unpack('<I',target.read(call-base,4))[0],call-base)==scroll_target
 for scrolling in (True,False):
  u=setup()
  value=nil+(0x20 if scrolling else 0x30);u.reg_write(regs[2],value)
  u.emu_start(call,base+scroll_target,count=2000)
  assert u.reg_read(R.UC_ARM64_REG_PC)==base+scroll_target and u.reg_read(regs[30])==call+4
  assert u.reg_read(regs[2])==value and u.reg_read(regs[15])==0x2f0000
 print('PASS workspace scroll bridge observes both bools at the original Dart call:',Path(planpath).name,flush=True)
 # The opening flag still reaches the stock reparent loop and keeps the
 # original press-cache guard. Closing runs the stock release path.
 def find_class_helpers(symbol_name):
  fns=list(target.names[symbol_name]);seen={s[0]for s in fns}
  prefix=symbol_name.rsplit('.',1)[0]+'._'
  for s in target.symbols:
   if s[2].startswith(prefix)and s[0]not in seen:fns.append(s);seen.add(s[0])
  return fns
 def word(pc):return struct.unpack('<I',target.read(pc,4))[0]
 def calls_to(fn_start,fn_size,callee):
  return [pc for pc in range(fn_start,fn_start+fn_size,4)if word(pc)&0xfc000000==0x94000000
          and branch_target(word(pc),pc)==callee]
 reparent=target.names['RustLibApiImpl.crateApiRecentsSfAnimAgentSfAnimAgentReparentIconToHome'][0][0]
 release=target.names['SfWindowAnimImplementor.releaseIconLayers'][0][0]
 precreate=target.names['SfWindowAnimImplementor._tryReusePreCreated'][0][0]
 (prepare,size,_),=[(s,sz,n)for s,sz,n in find_class_helpers('SfWindowAnimImplementor.prepareIconLayers')
                    if len(calls_to(s,sz,reparent))==1 and len(calls_to(s,sz,precreate))==1]
 reuse,=calls_to(prepare,size,reparent)
 press,=calls_to(prepare,size,precreate)
 cleanup,=[pc for pc in calls_to(prepare,size,release) if reuse<pc<press]
 (entry,raw),=[(at-base,raw)for at,raw,group in p['patches']
                if group==2 and len(raw) in (24,32) and prepare<=at-base<reuse]
 code=struct.unpack(f'<{len(raw)//8}I',bytes.fromhex(raw));load_words=len(code)-2
 assert entry<reuse and word(entry-4)&0xfff8001f==0x37200000
 guard,=[pc for pc in range(cleanup+4,press,4)if word(pc)&0xfff8001f==0x37200000 and press<branch_target(word(pc),pc)<prepare+size]
 release_start=cleanup-4 if word(cleanup-4)&0xffe00fe0==0xf84003a0 else cleanup-8
 assert code[:load_words]==tuple(word(guard-4*load_words+4*i)for i in range(load_words))
 assert branch_target(code[load_words],entry+4*load_words)==release_start
 resume=branch_target(code[load_words+1],entry+4*(load_words+1))
 assert entry+len(code)*4<=resume<reuse
 for opening,destination in [(True,resume),(False,release_start)]:
  u=setup();q(u,u.reg_read(regs[29])+immediate(code[0]),nil+(0x20 if opening else 0x30))
  assert struct.unpack('<I',u.mem_read(base+guard,4))[0]==word(guard)
  u.emu_start(base+entry,base+destination,count=4)
  assert u.reg_read(R.UC_ARM64_REG_PC)==base+destination
 print('PASS existing SF return layers use the stock release and recapture path:',Path(planpath).name,flush=True)
 # Apps opened from Recents still reach the OPEN_FROM_HOME/CLOSE_TO_HOME check
 # in canUseSfMode so returns to Home keep SF glass capture; OPEN_FROM_RECENTS
 # still fails that check.
 recents_guard=address(0x192d720)
 recents_origin=word(recents_guard-base)
 assert recents_origin&0xfff80000==0x37200000
 recents_next=branch_target(recents_origin,recents_guard)
 for from_recents in (True,False):
  u=setup()
  assert branch_target(wi(u,recents_guard),recents_guard)==recents_next
  u.reg_write(regs[recents_origin&31],nil+(0x20 if from_recents else 0x30))
  u.emu_start(recents_guard,recents_next,count=2)
  assert u.reg_read(R.UC_ARM64_REG_PC)==recents_next
 print('PASS Recents-origin returns reach the canUseSfMode animation-type check:',Path(planpath).name,flush=True)
 # Execute the optional badge pair on _MessageBoxPainter._drawText (fresh TLAB
 # black Color preserving alpha/colorSpace, never mutating shared pool Colors,
 # respecting write-barrier and TLAB bounds) and _MessageBoxPainter.getColorPaint
 # (white RGB floats while keeping 1-a intact).
 draw_s,draw_sz,_=target.names['_MessageBoxPainter._drawText'][0]
 copy_va=target.names['TextStyle.copyWith'][0][0]
 copy_call,=calls_to(draw_s,draw_sz,copy_va)
 text_site=copy_call+4
 text_store=word(text_site)
 text_len=8 if (text_store&0xffe0001f)==0x92800011 else 4
 text_slot=immediate(text_store)
 get_s,get_sz,_=target.names['_MessageBoxPainter.getColorPaint'][0]
 paint_color_va=target.names['Paint.color='][0][0]
 color_call,=calls_to(get_s,get_sz,paint_color_va)
 bg_sites=[pc for pc in range(color_call+4,get_s+get_sz,4) if (word(pc)&0xffe0fc1f)==0xb820681f]
 bg_site,=bg_sites
 bg_orig=word(bg_site);bg_buf=(bg_orig>>5)&31;bg_off=(bg_orig>>16)&31
 tag_w0,tag_w1=struct.unpack('<2I',u.mem_read(address(symbols['badge_color_tag']),8))
 color_tag=((tag_w0>>5)&0xffff)|(((tag_w1>>5)&0xffff)<<16)
 tlab_word=struct.unpack('<I',u.mem_read(address(symbols['badge_tlab_load']),4))[0]
 tlab_off=((tlab_word>>15)&0x7f)*8
 assert (color_tag&0xff)==0x1c and ((color_tag>>8)&0xf)==3 and tlab_off>0
 for alpha in [0.0,0.35,1.0]:
  u=setup();fp=u.reg_read(regs[29]);thread=0x2f8000;tlab_top=heap+0x36000;tlab_end=heap+0x36200
  style,shared_white,cs_obj=[heap+x for x in [0x35001,0x35101,0x35201]]
  u.reg_write(regs[26],thread);u.reg_write(regs[28],(0x08<<32)|1)
  q(u,thread+tlab_off,tlab_top);q(u,thread+tlab_off+8,tlab_end)
  w(u,style-1,0x0010001c);w(u,style+0xb,shared_white)
  w(u,shared_white-1,color_tag);ds(u,shared_white+7,[alpha,1.0,1.0,1.0]);w(u,shared_white+0x27,cs_obj)
  before=bytes(u.mem_read(shared_white-1,48))
  u.reg_write(regs[0],style);u.emu_start(base+text_site,base+text_site+text_len,count=200)
  assert u.reg_read(R.UC_ARM64_REG_PC)==base+text_site+text_len
  assert u.reg_read(regs[0])==style and qi(u,fp+text_slot)==style
  assert bytes(u.mem_read(shared_white-1,48))==before
  new_color=heap+wi(u,style+0xb)
  assert new_color==tlab_top+1 and qi(u,thread+tlab_off)==tlab_top+0x30
  assert qi(u,new_color-1)==color_tag
  assert struct.unpack('<4d',u.mem_read(new_color+7,32))==(alpha,0.0,0.0,0.0)
  assert wi(u,new_color+0x27)==(cs_obj&0xffffffff) and wi(u,new_color+0x2b)==(nil&0xffffffff)
 for guard_case in ('old-style','incremental-gc','tlab-full','null-color'):
  u=setup();fp=u.reg_read(regs[29]);thread=0x2f8000;tlab_top=heap+0x36000
  tlab_end=tlab_top+(0x20 if guard_case=='tlab-full' else 0x200)
  style,shared_white=[heap+x for x in [0x35001,0x35101]]
  u.reg_write(regs[26],thread);u.reg_write(regs[28],((0x0c if guard_case=='incremental-gc' else 0x08)<<32)|1)
  q(u,thread+tlab_off,tlab_top);q(u,thread+tlab_off+8,tlab_end)
  w(u,style-1,0x00100034 if guard_case=='old-style' else 0x0010001c)
  w(u,style+0xb,nil if guard_case=='null-color' else shared_white)
  w(u,shared_white-1,color_tag);ds(u,shared_white+7,[0.8,1.0,1.0,1.0])
  u.reg_write(regs[0],style);u.emu_start(base+text_site,base+text_site+text_len,count=200)
  assert qi(u,fp+text_slot)==style and qi(u,thread+tlab_off)==tlab_top
  assert wi(u,style+0xb)==((nil if guard_case=='null-color' else shared_white)&0xffffffff)
 for alpha in [0.0,0.4,1.0]:
  u=setup();pbuf=0x280000;inv_a=1.0-alpha
  u.mem_write(pbuf,struct.pack('<8f',0.0,0.95,0.12,0.18,inv_a,0.0,0.0,1.0))
  u.reg_write(regs[bg_buf],pbuf);u.reg_write(regs[bg_off],0x1c)
  saved=[u.reg_read(r)for r in regs];nzcv=u.reg_read(R.UC_ARM64_REG_NZCV)
  u.emu_start(base+bg_site,base+bg_site+4,count=100)
  assert u.reg_read(R.UC_ARM64_REG_PC)==base+bg_site+4
  got_r,got_g,got_b,got_inv_a=struct.unpack('<4f',u.mem_read(pbuf+4,16))
  assert (got_r,got_g,got_b)==(1.0,1.0,1.0) and abs(got_inv_a-inv_a)<1e-6
  assert wi(u,pbuf+0x1c)==0 and u.reg_read(R.UC_ARM64_REG_NZCV)==nzcv
  assert all(u.reg_read(r)==saved[i]for i,r in enumerate(regs)if i not in (16,17))
 print('PASS optional badge black TLAB text, write-barrier/TLAB guards, white Paint._data RGB preserving 1-a:',Path(planpath).name,flush=True)
 # Folder preview glass: exercise dynamic Default (and Pair when present) joins,
 # verifying real safepoint return PCs, register moves and join-instruction replay.
 if p['ready']&256:
  preview_patches={at-base:raw for at,raw,group in p['patches'] if group==256 and len(raw)==8}
  ctx_pc=anchors[0x155ff60]
  ctx_slot=immediate(word(ctx_pc))
  item_s,item_sz,_=next(s for s in target.symbols if s[0]<=ctx_pc<s[0]+s[1])
  build_bg_call=address(0x1868cd8)
  build_bg=branch_target(struct.unpack('<I',target.read(build_bg_call-base,4))[0],build_bg_call)
  stack_start,stack_end=address(0x1868a60),address(0x1868adc)
  stack_alloc_calls=[pc for pc in range(stack_start,stack_end,4)if struct.unpack('<I',target.read(pc-base,4))[0]&0xfc000000==0x94000000]
  stack_stubs=[branch_target(struct.unpack('<I',target.read(pc-base,4))[0],pc) for pc in stack_alloc_calls]
  rb_call=address(0x15f1508)
  rb_stub=branch_target(struct.unpack('<I',target.read(rb_call-base,4))[0],rb_call)
  disable_va=target.names['IconDisableFilter.buildDisableIcon'][0][0]
  def_call,=calls_to(item_s,item_sz,disable_va)
  def decode_expected_join(call_pc):
   w1=word(call_pc+4)
   if (w1&0xfc000000)==0x14000000:return call_pc+4,branch_target(w1,call_pc+4),0
   assert (w1&0xffffffe0)==0xaa0003e0
   w2=word(call_pc+8);assert (w2&0xfc000000)==0x14000000
   return call_pc+4,branch_target(w2,call_pc+8),w1&31
  preview_cases=[('default',*decode_expected_join(def_call))]
  pair_va=target.names['PairUtils.buildPairIconWidget'][0][0]
  def_builder_va=target.names['FolderPreviewIcon._buildDefaultIconWidget'][0][0]
  pair_c,=calls_to(item_s,item_sz,pair_va);def_bc,=calls_to(item_s,item_sz,def_builder_va)
  badge_vas={s[0] for s in target.names['BadgeIconMixin.buildBadgeIcon']}
  pair_badge=[pc for pc in range(pair_c+4,def_bc,4)if (word(pc)&0xfc000000)==0x94000000 and branch_target(word(pc),pc) in badge_vas]
  if len(pair_badge)==1:
   sp_pc,join_pc,in_reg=decode_expected_join(pair_badge[0])
   if join_pc in preview_patches:preview_cases.append(('pair',sp_pc,join_pc,in_reg))
  if Path(planpath).stem!='preview-pair-skipped':assert len(preview_cases)==2,preview_cases
  for label,sp_pc,join_pc,in_reg in preview_cases:
   assert join_pc in preview_patches,(label,hex(join_pc))
   join_orig=word(join_pc)
   u=setup();fp=u.reg_read(regs[29]);sp=u.reg_read(regs[15])
   this_obj,ctx_obj,width_box,ctrl_obj,icon_w,bg_w,arr_w,list_w,stack_w,rb_w=[heap+0x31001+i*0x100 for i in range(10)]
   q(u,fp-8,this_obj);q(u,fp+ctx_slot,ctx_obj)
   w(u,ctx_obj+0x17,width_box);w(u,ctx_obj+0x1b,ctrl_obj)
   w(u,rb_w+7,nil);w(u,rb_w+0xb,nil)
   u.reg_write(regs[in_reg],icon_w)
   seen=[]
   def preview_hook(u,pc,size,data):
    if pc==build_bg:
     assert u.reg_read(regs[1])==width_box and u.reg_read(regs[30])==address(0x1868a48)
     dfp=u.reg_read(regs[29])
     assert qi(u,dfp+8)==base+sp_pc and qi(u,dfp-8)==icon_w
     seen.append('bg');u.reg_write(regs[0],bg_w)
    elif pc==stack_stubs[0]:
     assert u.reg_read(regs[30])==stack_alloc_calls[0]+4
     seen.append('array');u.reg_write(regs[0],arr_w)
    elif pc==stack_stubs[1]:
     assert u.reg_read(regs[30])==stack_alloc_calls[1]+4
     seen.append('list');u.reg_write(regs[0],list_w)
    elif pc==stack_stubs[2]:
     assert u.reg_read(regs[30])==stack_alloc_calls[2]+4
     seen.append('stack');u.reg_write(regs[0],stack_w)
    elif pc==rb_stub:
     assert u.reg_read(regs[30])==address(0x15f150c)
     bfp=u.reg_read(regs[29])
     assert qi(u,bfp+8)==base+sp_pc and qi(u,bfp-8)==stack_w
     seen.append('boundary');u.reg_write(regs[0],rb_w)
    else:return
    u.reg_write(R.UC_ARM64_REG_PC,u.reg_read(regs[30]))
   u.hook_add(UC_HOOK_CODE,preview_hook)
   u.emu_start(base+join_pc,base+join_pc+4,count=4000)
   assert u.reg_read(R.UC_ARM64_REG_PC)==base+join_pc+4,(label,hex(u.reg_read(R.UC_ARM64_REG_PC)))
   assert seen==['bg','array','list','stack','boundary'],(label,seen)
   assert u.reg_read(regs[29])==fp and u.reg_read(regs[15])==sp
   assert wi(u,rb_w+0xb)==(stack_w&0xffffffff) and wi(u,rb_w+7)==(nil&0xffffffff)
   assert wi(u,arr_w+0xf)==(bg_w&0xffffffff) and wi(u,arr_w+0x13)==(icon_w&0xffffffff)
   assert u.reg_read(regs[in_reg])==rb_w
   if (join_orig&0xffe0ffe0)==0xaa0003e0 and ((join_orig>>16)&31)==in_reg:
    assert u.reg_read(regs[join_orig&31])==rb_w
   elif (join_orig&0xffe00fe0)==0xf84003a0 and immediate(join_orig)==-8:
    assert u.reg_read(regs[join_orig&31])==this_obj
  print('PASS dynamic folder preview glass joins, safepoints, register moves and replay:',Path(planpath).name,flush=True)
 # The flight source distinguishes duplicate icons in different containers.
 # Reuse the original component/user interpolation and its GC return PCs.
 if anchors.get(0x1c89bc8):
  tail=address(0x942184);start,size,_=target.names['AppInfoModel.getcomponentNameString'][0]
  calls=[(pc,branch_target(int.from_bytes(target.read(pc,4),'little'),pc))for pc in range(tail-base,start+size,4)if int.from_bytes(target.read(pc,4),'little')&0xfc000000==0x94000000]
  allocate=calls[0];interpolate=next(call for call in calls if call[1]==target.names['_StringBase._interpolate'][0][0])
  separator_load=next(int.from_bytes(target.read(pc,4),'little')for pc in range(tail-base,interpolate[0],4)if int.from_bytes(target.read(pc,4),'little')&0xffc003ff==0xf9400370)
  for recommended,identity,user in [(True,-1,0),(True,128,10),(False,-1,0),(False,128,10)]:
   u=setup();fp=u.reg_read(regs[29]);sp=u.reg_read(regs[15])
   model,hero,package,component,separator,prefix,result,array=[heap+x for x in [0x35001,0x36001,0x37001,0x37101,0x37201,0x37301,0x38001,0x39001]]
   u.mem_write(model+7,struct.pack('<q',identity));q(u,model+0x73,user)
   w(u,hero+7,package);w(u,hero+11,component)
   for obj,data in [(package,b'recent_example'if recommended else b'ordinary_example'),(prefix,b'recent_')]:
    w(u,obj+7,len(data)*2);u.mem_write(obj+15,data)
   add,load=struct.unpack('<2I',u.mem_read(address(symbols['source_tag_prefix']),8))
   prefix_offset=immediate(add)+immediate(load);q(u,0x300000+prefix_offset,prefix)
   # Leave every other frame slot null: the current compiler's exact source
   # slot must be replayed, including the shift between the two launchers.
   for off in range(-0x200,0,8):q(u,fp+off,nil)
   hero_word=struct.unpack('<I',u.mem_read(address(symbols['source_tag_hero']),4))[0]
   q(u,fp+immediate(hero_word),hero)
   q(u,0x300000+((separator_load>>10)&4095)*8,separator)
   u.reg_write(regs[1],model);u.reg_write(regs[30],0x3f0000);seen=[]
   def source_call(u,pc,size,data):
    if pc==base+allocate[1]:
     assert u.reg_read(regs[30])==base+allocate[0]+4
     assert u.reg_read(regs[2])==10
     frame=u.reg_read(regs[29]);assert qi(u,frame-0x18)==model and qi(u,frame-0x10)==hero
     assert qi(u,frame-8)==package
     seen.append('allocate');u.reg_write(regs[0],array)
    elif pc==base+interpolate[1]:
     assert u.reg_read(regs[30])==base+interpolate[0]+4
     assert qi(u,u.reg_read(regs[15]))==array
     assert [wi(u,array+off)for off in [15,19,23,27,31]]==[int(v)&0xffffffff for v in [package,separator,component,separator,user*2]]
     seen.append('interpolate');u.reg_write(regs[0],result)
    elif pc==0x3f0000:
     assert u.reg_read(regs[1])==model
     assert u.reg_read(regs[30])==address(0x1c89bcc)
     seen.append('canonical');u.reg_write(regs[0],result)
    else:return
    u.reg_write(R.UC_ARM64_REG_PC,u.reg_read(regs[30]))
   u.hook_add(UC_HOOK_CODE,source_call)
   u.emu_start(address(0x1c89bc8),address(0x1c89bcc),count=10000)
   assert u.reg_read(R.UC_ARM64_REG_PC)==address(0x1c89bcc)
   assert u.reg_read(regs[0])==result and u.reg_read(regs[29])==fp and u.reg_read(regs[15])==sp
   assert seen==(['allocate','interpolate']if recommended else['canonical'])
  print('PASS recommendation source/user tags; ordinary/desktop dispatch and original Dart safepoints:',Path(planpath).name,flush=True)
 caches=target.names.get('BigIconGetUtil.loadFlightImage',[])
 if caches:
  cache=caches[0][0];capture=target.names['RenderRepaintBoundary.toImage'][0][0]
  for name in ['SfAnimIconCapture._buildLayersFromIconInfo','SfWindowAnimImplementor.prepareIconLayers']:
   fn_matches=[]
   for start,size,_ in find_class_helpers(name):
    calls={}
    for off in range(0,size,4):
     w_ins=word(start+off)
     if w_ins&0xfc000000==0x94000000:calls.setdefault(branch_target(w_ins,start+off),[]).append(start+off)
    if len(calls.get(cache,[]))==1 and calls.get(capture):fn_matches.append(calls)
   assert len(fn_matches)==1,(name,len(fn_matches))
   calls=fn_matches[0]
   live_capture=min(at for at in calls[capture] if at>calls[cache][0])
   for cached in [nil,heap+0x35001]:
    u=setup();boundary=heap+0x36001;fp=u.reg_read(regs[29])
    for off in range(-1024,0,8):q(u,fp+off,boundary)
    u.reg_write(regs[0],cached)
    u.emu_start(base+calls[cache][0]+4,base+live_capture,count=100)
    assert u.reg_read(R.UC_ARM64_REG_PC)==base+live_capture
    assert u.reg_read(regs[1])==boundary
    assert any(qi(u,fp+off)==nil+0x30 for off in range(-1024,0,8))
  print('PASS current attached boundaries replace cached/static flight images on both animation paths:',Path(planpath).name,flush=True)
 u=setup()
 expected_context_slot=immediate(word(anchors[0x155ff60]))
 relocated_slots={}
 slot_syms=('preview_context_width','preview_context_key','preview_capture_layers','preview_capture_window')
 if anchors.get(0x1c89bc8):slot_syms=('source_tag_hero',)+slot_syms
 for sym in slot_syms:
  ins=struct.unpack('<I',u.mem_read(address(symbols[sym]),4))[0]
  assert (ins&0xffe0001f)==0x92800011,(sym,hex(ins))
  slot=immediate(ins)
  assert -65536<=slot<=-8 and slot%8==0,(sym,slot)
  relocated_slots[sym]=slot
 assert relocated_slots['preview_context_width']==expected_context_slot and relocated_slots['preview_context_key']==expected_context_slot,relocated_slots
 print('PASS relocated frame slots decode negative 8-byte aligned offsets and match closure context:',Path(planpath).name,flush=True)
 u=setup();cfg=struct.unpack('<31I',u.mem_read(address(0x2003600),124))
 scene_layer,scene_bounds,scene_round,scene_view=struct.unpack('<4i',u.mem_read(address(0x2003600)+124,16))
 clip,opacity,rrect,color_filter=struct.unpack('<4I',u.mem_read(address(0x2003600)+140,16))
 scene_return=address(0x1a7efa0)
 def original_word(pc):return struct.unpack('<I',target.read(pc-base,4))[0]
 assert [scene_layer,scene_bounds,scene_round]==[immediate(original_word(scene_return+offset))for offset in (-16,-12,8)]
 def prepare_scene(u,child,root,bounds,floor):
  # RenderView.configuration moved, along with the scene frame slots.
  view,conf,physical=heap+0x10701,heap+0x10801,heap+0x10901
  w(u,root+cfg[12],view);w(u,view+cfg[10],conf);w(u,conf+cfg[11],physical)
  ds(u,physical+cfg[13],[1120]);ds(u,physical+cfg[14],[2436])
  # Poison the reference slots before setting the current launcher layout.
  for offset in range(-0xa8,-0x78,8):q(u,0x2fb000+offset,nil)
  q(u,0x2fb000+scene_layer,child);q(u,0x2fb000+scene_bounds,bounds)
  q(u,0x2fb000+scene_round,nil+(0x20 if floor else 0x30));q(u,0x2fb000+scene_view,0)
  q(u,0x2fa008,scene_return)
 # Match only the first full-size, non-interactive shape in the root group.
 for case in ['plate','color','cloned-view','layout-child','photo','vector','button','sized','nested','later-child','single-child']:
  u=setup();state,view,control,layout,parent,owner,children,items,drawable=[heap+0x20001+i*0x1000 for i in range(9)]
  w(u,state+cfg[25],view);w(u,view+cfg[25],control);w(u,control-1,(cfg[16]<<12)|0x600)
  w(u,control+cfg[19],layout);ds(u,layout+cfg[23],[-1]);ds(u,layout+cfg[24],[-1])
  w(u,control+cfg[22],nil);w(u,control+cfg[20],parent);w(u,parent+cfg[25],owner)
  w(u,owner+cfg[20],nil);w(u,owner+cfg[21],children);w(u,children+cfg[26],6);w(u,children+cfg[27],items);w(u,items+cfg[28],view)
  w(u,drawable-1,((cfg[18] if case=='color' else cfg[17])<<12)|0x600)
  if case in ['photo','vector']:w(u,drawable-1,((cfg[17]+(0x10 if case=='photo'else 0x11))<<12)|0x600)
  if case=='button':w(u,control+cfg[22],heap+0x30001)
  if case=='sized':ds(u,layout+cfg[24],[24])
  if case=='nested':w(u,owner+cfg[20],heap+0x30001)
  if case=='later-child':w(u,items+cfg[28],heap+0x30001)
  if case=='cloned-view':w(u,items+cfg[28],heap+0x30001);w(u,heap+0x30001+cfg[25],control)
  if case=='layout-child':w(u,items+cfg[28],heap+0x30001);w(u,heap+0x30000,(cfg[30]<<12)|0x600);w(u,heap+0x30001+cfg[29],view)
  if case=='single-child':w(u,children+cfg[26],2)
  before=bytes(u.mem_read(heap+0x20000,0x9000));u.reg_write(regs[1],state);u.reg_write(regs[2],drawable);u.reg_write(regs[30],0x400000)
  # Seed the current binary's canonical empty Widget pool slot. A null return
  # crashes FlutterImageViewController.cacheDrawableWidget's non-null map.
  empty=address(symbols['android_empty_widget']);add,ldr=struct.unpack('<2I',u.mem_read(empty,8))
  pool_offset=((add>>10)&4095)*(4096 if add&(1<<22)else 1)+((ldr>>10)&4095)*8
  q(u,0x300000+pool_offset,heap+0x3e001)
  hidden=case in ['plate','color','cloned-view','layout-child'];end=0x400000 if hidden else address(0x11971e4)+4
  u.emu_start(address(symbols['android_image_plate']),end,count=10000)
  assert u.reg_read(R.UC_ARM64_REG_PC)==end,case
  if hidden:assert u.reg_read(regs[0])==heap+0x3e001
  assert bytes(u.mem_read(heap+0x20000,0x9000))==before,case
 print('PASS native relocated shape background detection; photos, controls, nested panels and provider state retained:',Path(planpath).name,flush=True)
 for kind,scope,floor in [(1,0x1b25bec,True),(2,0x1c887e4,False),(3,0x1b18ac0,True)]:
  u=setup();child,root,data,bounds=ns['scene'](u,floor=floor)
  w(u,child-1,(cfg[3]<<12)|0x500);w(u,root-1,(cfg[2]<<12)|0x700)
  picture=heap+0x13001
  w(u,child+0x47,picture);w(u,picture-1,(cfg[15]<<12)|0x600)
  w(u,picture+0x1f,child);w(u,picture+0x37,nil);w(u,picture+0x47,nil)
  w(u,picture+0x23,nil+0x30)
  prepare_scene(u,child,root,bounds,floor)
  q(u,0x2fc008,address(scope))
  # Compiler changed the image local slot in 9226; the gateway must replay it.
  for i in range(32):u.reg_write(getattr(R,f'UC_ARM64_REG_Q{i}'),0x112233445566778899aabbccddeeff00+i)
  vectors=[u.reg_read(getattr(R,f'UC_ARM64_REG_Q{i}'))for i in range(32)]
  u.reg_write(R.UC_ARM64_REG_NZCV,0xa0000000)
  u.emu_start(address(symbols['root_gateway']),address(0x9e2744),count=4000000)
  assert u.reg_read(R.UC_ARM64_REG_NZCV)==0xa0000000
  assert qi(u,0x2f9ff8)==root
  assert wi(u,picture+0x23)==(nil+0x20)&0xffffffff
  b=struct.unpack('<4d',u.mem_read(bounds+7,32));assert int(b[0])-1048576==69 and int(b[1])-1048576==802
  assert vectors==[u.reg_read(getattr(R,f'UC_ARM64_REG_Q{i}'))for i in range(32)]
  assert qi(u,0x2fb000+scene_view)==kind<<29
  rounding=math.floor if floor else math.ceil
  assert rounding((b[2]-b[0])*2.85)==1120 and rounding((b[3]-b[1])*2.85)==2436
  # Use the live frame chain and shifted parent slots in the ancestor hook.
  q(u,0x2f9000,0x2fa000);q(u,0x2f9008,address(0x9e2754))
  u.reg_write(regs[29],0x2f9000);u.reg_write(regs[30],0x3f0000);u.reg_write(regs[0],child)
  u.emu_start(address(symbols['limit_test']),0x3f0000,count=2000)
  assert u.reg_read(regs[16])==1
  # Both patched returns mark the image, then replay the current Dart store.
  image,native=heap+0x11001,heap+0x11101
  w(u,image+7,native);q(u,image+15,1120);q(u,image+23,2436)
  u.reg_write(regs[29],0x2fb000);u.reg_write(regs[0],image)
  mark=address(0x1a7f0d4 if floor else 0x1a7f244)
  u.emu_start(mark,mark+4,count=10000)
  assert u.reg_read(R.UC_ARM64_REG_PC)==mark+4 and qi(u,image+15)==171
  assert qi(u,0x2fb000+immediate(original_word(mark)))==image
 print('PASS relocated scene slots, floor/ceil writeback, material stage and current capture scopes:',Path(planpath).name,flush=True)
 # The relocated identity call must run the current ELF's leaf with the
 # Dart thread, and the detached export must use the new scene/view slots.
 u=setup();child,root,data,bounds=ns['scene'](u)
 w(u,child-1,(cfg[3]<<12)|0x500);w(u,child+3,0)
 w(u,root-1,(cfg[2]<<12)|0x700)
 prepare_scene(u,child,root,bounds,True)
 q(u,0x2fc008,address(0x1b25bec))
 thread=0x2f8000
 u.reg_write(regs[26],thread);q(u,thread+0x8b0,17)
 assert address(symbols['dart_layer_hash'])==base+target.names['_getHash'][0][0]
 u.emu_start(address(symbols['root_gateway']),address(0x9e2744),count=4000000)
 assert qi(u,0x2f9ff8)==root and wi(u,child+3)
 placement=0x2f0000-112+32
 assert qi(u,placement+64)==child and wi(u,placement+72)==wi(u,child+3)
 w(u,child+0x1f,nil);q(u,0x2f9ff8,child)
 q(u,0x2fc008,address(0x1c887e4));q(u,0x2fb000+scene_view,nil)
 ds(u,bounds+7,[0,0,60,60])
 ds(u,data+0x17,[2.85,0,0,0,0,2.85,0,0,0,0,1,0,-69,-802,0,1])
 u.emu_start(address(symbols['root_gateway']),address(0x9e2744),count=4000000)
 assert qi(u,0x2f9ff8)==child and qi(u,0x2fb000+scene_view)==2<<29
 assert int(struct.unpack('<d',u.mem_read(bounds+7,8))[0])-1048576==69
 print('PASS relocated Dart identity leaf and detached return geometry:',Path(planpath).name,flush=True)
 # Both SF routes preserve alpha for plain and child-filtered boundaries.
 # A material found after visiting a filtered sibling still needs the viewport.
 open_scopes=(0x1b48494,0x1b49f2c)
 return_scopes=(0x1c89e44,0x1c8ae94)
 cases=[(scope,closing,shape)
        for closing,scopes in ((False,open_scopes),(True,return_scopes))
        for scope in scopes for shape in ('plain','filtered','material')]
 for scope,closing,shape in cases:
  u=setup();child,root,data,bounds=ns['scene'](u)
  w(u,root-1,(cfg[2]<<12)|0x700)
  first,second,paint,fade,tint,clip_rect,art=(heap+0x13001+i*0x100 for i in range(7))
  w(u,child-1,(cfg[3]<<12)|0x500);w(u,child+0x47,first)
  if shape=='plain':
   layers=((first,cfg[15],child,second,nil),(second,cfg[15],child,nil,nil))
  else:
   layers=(
    (first,cfg[4],child,second,paint),(paint,cfg[15],first,nil,nil),
    (second,clip,child,nil,fade),(fade,opacity,second,nil,tint),
    (tint,color_filter,fade,nil,clip_rect),(clip_rect,rrect,tint,nil,art),
    (art,cfg[0] if shape=='material' else cfg[15],clip_rect,nil,nil),
   )
  for layer,tag,parent,sibling,descendant in layers:
   w(u,layer-1,(tag<<12)|0x600)
   w(u,layer+0x1f,parent);w(u,layer+0x37,sibling);w(u,layer+0x47,descendant)
  prepare_scene(u,child,root,bounds,True)
  q(u,0x2fc008,address(scope))
  if closing:q(u,0x2fd008,address(0x1c887e4))
  original_bounds=bytes(u.mem_read(bounds+7,32))
  original_transform=bytes(u.mem_read(data+0x17,128))
  u.emu_start(address(symbols['root_gateway']),address(0x9e2744),count=4000000)
  assert u.reg_read(R.UC_ARM64_REG_PC)==address(0x9e2744)
  if shape=='material':
   assert qi(u,0x2f9ff8)==root and qi(u,0x2fb000+scene_view)==(2 if closing else 1)<<29
  else:
   assert qi(u,0x2f9ff8)==child and qi(u,0x2fb000+scene_view)==0
   assert bytes(u.mem_read(bounds+7,32))==original_bounds
   assert bytes(u.mem_read(data+0x17,128))==original_transform
 print('PASS local shortcut snapshots with child filters and viewport fallback for nested materials:',Path(planpath).name,flush=True)
 # Execute mark, clone and the actual byte-export gateway after compaction.
 u=setup();child,root,data,bounds=ns['scene'](u)
 w(u,child-1,(cfg[3]<<12)|0x500);w(u,root-1,(cfg[2]<<12)|0x700)
 if cfg[10]!=0x5b:w(u,heap+0x10701+0x5b,nil)
 w(u,heap+0x10701+cfg[10],heap+0x10801)
 prepare_scene(u,child,root,bounds,True);q(u,0x2fc008,address(0x1b25bec))
 u.emu_start(address(symbols['root_gateway']),address(0x9e2744),count=4000000)
 image,native,clone=heap+0x11001,heap+0x11101,heap+0x11201
 w(u,image+7,native);q(u,image+15,1120);q(u,image+23,2436);u.reg_write(regs[29],0x2fb000);u.reg_write(regs[0],image)
 u.emu_start(address(symbols['mark_floor']),address(0x1a7f0d8),count=10000)
 assert qi(u,image+15)==171 and wi(u,image+11)>>25==0x15
 u.reg_write(regs[29],0x2fd000);u.reg_write(regs[1],image);u.reg_write(regs[2],171)
 u.emu_start(address(symbols['clone_pack']),address(0xa10560),count=1000);packed=qi(u,0x2fcff0)
 w(u,clone+7,native);q(u,clone+23,171);u.reg_write(regs[1],packed);u.reg_write(regs[3],clone)
 u.emu_start(address(symbols['clone_unpack']),address(0xa1058c),count=1000)
 assert wi(u,clone+11)==wi(u,image+11)
 buffer=0x50000000;u.mem_map(buffer,0x1000000);raw=bytearray(1120*2436*4)
 for row in range(802,973):
  for col in range(69,240):struct.pack_into('<I',raw,(row*1120+col)*4,0xff000000|(row<<12)|col)
 u.mem_write(buffer,bytes(raw));array=heap+0x12001;w(u,array-1,(0x75<<12)|0x200);q(u,array+7,buffer);w(u,array+0x13,len(raw)*2)
 u.reg_write(regs[29],0x2fe000);fp_offset=cfg[9]-(1<<32)if cfg[9]>>31 else cfg[9];q(u,0x2fe000+fp_offset,clone);u.reg_write(regs[0],array)
 u.emu_start(address(symbols['bytes_gateway']),address(0x1c8a790)+4,count=4000000)
 expected=b''.join(bytes(raw[((802+row)*1120+69)*4:((802+row)*1120+240)*4])for row in range(171))
 assert bytes(u.mem_read(buffer,len(expected)))==expected and wi(u,array+0x13)==len(expected)*2
 # SF's result builder exports directly through mode 2 without bytes_gateway.
 u.mem_write(buffer,bytes(raw));w(u,array+0x13,len(raw)*2)
 u.reg_write(regs[29],0x2ff000);q(u,0x2feff0,clone);u.reg_write(regs[1],array)
 u.emu_start(address(symbols['result_gateway']),address(0x1b493c4),count=4000000)
 assert bytes(u.mem_read(buffer,len(expected)))==expected and wi(u,array+0x13)==len(expected)*2
 assert qi(u,0x2fefe8)==array and qi(u,0x2fefd0)==171 and qi(u,0x2fefd8)==171
 # Relocated inline foreground hooks replay the actual compiler's store slots.
 for label,site in [('android_text_inline',0x105ca20),('android_spanned_text',0xd0ebb0),('android_hint_text',0x11b854c)]:
  store=struct.unpack('<I',target.read(address(site)-base,4))[0];reg=store&31
  u=setup();u.reg_write(regs[reg],0x7f22cc99)
  u.emu_start(address(symbols[label]),address(site)+4,count=100)
  assert qi(u,0x2fa000+immediate(store))==0x7fffffff
 # Both rich-text layouts retain the supplied alpha, including the old
 # renderer's separate combined-alpha path.
 for alpha in (0,0x7f,0xff):
  u=setup();u.reg_write(regs[0],(alpha<<24)|0x22cc99)
  if anchors[0xd0fae4]:
   site=address(0xd0fae4);store=struct.unpack('<I',target.read(site-base,4))[0]
   u.emu_start(site,site+4,count=100)
   assert qi(u,0x2fa000+immediate(store))==(alpha<<24)|0xffffff
  else:
   site=address(0xd0fa54);u.emu_start(site,site+4,count=100)
   assert u.reg_read(regs[1])==(alpha<<24)|0xffffff
   u.reg_write(regs[2],alpha<<24);site=address(0xd0fae0);u.emu_start(site,site+4,count=100)
   assert u.reg_read(regs[0])==(alpha<<24)|0xffffff
 for site in (0x10b5a98,0x10b64d4,0x10b7588):
  u=setup();at=address(site)
  original=struct.unpack('<I',target.read(at-base,4))[0]
  assert any(s[0]==branch_target(original,at-base)for s in target.names['RenderViewDecorationMixin.paintViewBackground'])
  u.emu_start(at,at+4,count=10)
  assert u.reg_read(regs[0])==nil
 for label,site,reg in [('maml_text_color',0x180b6e8,4),('maml_filter_color',0x18072a8,3)]:
  u=setup();col=heap+0x25001;ds(u,col+7,[0.6,0.2,0.4,0.8]);u.reg_write(regs[0],col)
  u.emu_start(address(symbols[label]),address(site)+4,count=100)
  assert struct.unpack('<4d',u.mem_read(col+7,32))==(0.6,1.0,1.0,1.0) and u.reg_read(regs[reg])==col
 adapted=p.get('adapted_widget_paths',0)
 if adapted&128:
  filter_call=address(0x11f8fa4);load_child=address(0x11f8fc0);allocate_call=load_child+4
  original_call=struct.unpack('<I',target.read(allocate_call-base,4))[0]
  allocator=branch_target(original_call,allocate_call)
  filter_value,child,widget=[heap+off for off in (0x15001,0x16001,0x17001)]
  return_pc=0x3ef000
  entry=address(symbols['wrap_compound_widget'])
  site,= [at for at,raw,group in p['patches'] if group==128 and len(raw)==8
          and branch_target(struct.unpack('<I',bytes.fromhex(raw))[0],at)==entry]
  u=setup();u.reg_write(regs[2],child);u.reg_write(regs[30],return_pc);calls=[]
  frame=u.reg_read(regs[29]);stack=u.reg_read(regs[15]);native_stack=u.reg_read(R.UC_ARM64_REG_SP)
  def wrap_calls(u,pc,size,data):
   if pc==address(0x18a95d8):
    assert u.reg_read(regs[30])==filter_call+4
    assert qi(u,u.reg_read(regs[29])-8)==child
    calls.append('filter');u.reg_write(regs[0],filter_value)
   elif pc==allocator:
    assert u.reg_read(regs[30])==allocate_call+4
    assert qi(u,u.reg_read(regs[29])-0x18)==filter_value
    calls.append('allocator');u.reg_write(regs[0],widget)
   else:return
   u.reg_write(R.UC_ARM64_REG_PC,u.reg_read(regs[30]))
  u.hook_add(UC_HOOK_CODE,wrap_calls);u.emu_start(site,return_pc,count=200)
  assert calls==['filter','allocator'] and u.reg_read(regs[0])==widget
  assert wi(u,widget+0xb)==child&0xffffffff and wi(u,widget+0xf)==filter_value&0xffffffff
  assert u.reg_read(regs[29])==frame and u.reg_read(regs[15])==stack and u.reg_read(R.UC_ARM64_REG_SP)==native_stack
  # Stock calls into the shared factory still dispatch to their original
  # setState and replay the original load of the receiver on return.
  u=setup();fp=u.reg_read(regs[29]);q(u,fp-0x10,child);u.reg_write(regs[1],child)
  set_state=branch_target(struct.unpack('<I',target.read(filter_call-base,4))[0],filter_call)
  def state_return(u,pc,size,data):
   assert u.reg_read(regs[1])==child and u.reg_read(regs[30])==filter_call+4
   u.reg_write(regs[0],nil);u.reg_write(R.UC_ARM64_REG_PC,filter_call+4)
  u.hook_add(UC_HOOK_CODE,state_return,begin=set_state,end=set_state)
  u.emu_start(filter_call,filter_call+8,count=50)
  assert u.reg_read(regs[0])==child
  print('PASS original Dart wrapper keeps both call return PCs, original child, canonical filter, and frame:',Path(planpath).name,flush=True)
 if adapted&16:
  site=address(0x1199b64);resume=site+4
  matrix=address(0x18a95d8);getter=0x3f0800
  for background_only,callee in [(True,getter),(False,matrix)]:
   u=setup();state=heap+0x12001;receiver=heap+0x14001;result=heap+0x15001
   q(u,u.reg_read(regs[29])-0x10,state);w(u,state+0x3b,nil+(0x20 if background_only else 0x30))
   q(u,0x320000+8*5,getter);u.reg_write(regs[21],0x320000);u.reg_write(regs[30],5);u.reg_write(regs[1],receiver)
   reached=[]
   def filter_return(u,pc,size,data):
    assert u.reg_read(regs[30])==resume and u.reg_read(regs[1])==receiver
    reached.append(pc);u.reg_write(regs[0],result);u.reg_write(R.UC_ARM64_REG_PC,resume)
   u.hook_add(UC_HOOK_CODE,filter_return,begin=callee,end=callee)
   u.emu_start(site-4,resume,count=20)
   assert reached==[callee] and u.reg_read(regs[0])==result
  print('PASS background-only drawables keep a single matrix and the original getter return PC:',Path(planpath).name,flush=True)
 if adapted&64:
  matrix=address(0x18a95d8);filter_value=heap+0x15001
  for name in ('_VectorDrawableBoxState._buildLiveCached','_VectorDrawableBoxState._renderScene'):
   symbol,size,_=target.names[name][0]
   sites=[at for at,raw,group in p['patches'] if group==64 and base+symbol<=at<base+symbol+size]
   select,call,resume=sorted(sites)
   u=setup();assert branch_target(struct.unpack('<I',u.mem_read(call,4))[0],call)==matrix
   assert branch_target(struct.unpack('<I',u.mem_read(select,4))[0],select)==select+12
   join=branch_target(struct.unpack('<I',u.mem_read(resume+4,4))[0],resume+4)
   def matrix_return(u,pc,size,data):
    assert u.reg_read(regs[30])==resume
    u.reg_write(regs[0],filter_value);u.reg_write(R.UC_ARM64_REG_PC,resume)
   u.hook_add(UC_HOOK_CODE,matrix_return,begin=matrix,end=matrix);u.emu_start(call,join,count=20)
   assert u.reg_read(regs[3])==filter_value
  print('PASS vector live renderers replace the original filter and retain the original safepoints:',Path(planpath).name,flush=True)
 if target.names['DensitySemantics.layoutDensity']:
  density=base+target.names['DensitySemantics.physicalDensity'][0][0]
  sources={s[0]+base for name in ('DensitySemantics.layoutDensity','DensitySemantics.dimensionDensity') for s in target.names[name]}
  density_sites=[]
  for at,raw,group in p['patches']:
   word=struct.unpack('<I',bytes.fromhex(raw))[0]if len(raw)==8 else 0
   if group==4 and word&0xfc000000==0x94000000 and branch_target(word,at)==density:density_sites.append(at)
  assert density_sites
  for site in density_sites:
   original=struct.unpack('<I',target.read(site-base,4))[0]
   assert branch_target(original,site)in sources
   u=setup()
   for reg,value in [(R.UC_ARM64_REG_D0,0.95),(R.UC_ARM64_REG_D1,3.0)]:
    u.reg_write(reg,struct.unpack('<Q',struct.pack('<d',value))[0])
   u.emu_start(site,site+4,count=60)
   actual=struct.unpack('<d',struct.pack('<Q',u.reg_read(R.UC_ARM64_REG_D0)))[0]
   assert abs(actual-3.0/0.95)<1e-12
  print('PASS Android resource layout and text use the original host density conversion:',Path(planpath).name,flush=True)
 for group,sites in [(16,[0xc5c000,0x119800c,0x1199580,0x1199b64,0x1807348,0x19b08dc]),(64,[0x137a9fc]),(128,[0x11b72c0])]:
  if adapted&group:continue
  if p['ready']&group:
   for site in sites:
    word=struct.unpack('<I',u.mem_read(address(site),4))[0]
    assert branch_target(word,address(site))==address(0x18a95d8)
  else:
   assert all(not(patch_group&group)for _,_,patch_group in p['patches'])
 assert 7<=cfg[6]<2048 and cfg[6]%4==3
 fp=cfg[9]-(1<<32)if cfg[9]>>31 else cfg[9];assert -2048<=fp<0 and fp%8==0
 if p['ready']&1024:
  # StretchedIconLayer non-SF flights (such as landscape returns) wrap normal
  # icons and masked large icons in buildDesktopIcon's glass Stack with Opacity
  # while skipping widgets, unmasked large icons, zero/NaN opacity and non-uniform radii.
  build_bg_call=address(0x1868cd8)
  build_bg=branch_target(original_word(build_bg_call),build_bg_call)
  opacity_call=address(0x136d328)
  opacity_stub=branch_target(original_word(opacity_call),opacity_call)
  stack_start,stack_end=address(0x1868a60),address(0x1868adc)
  stack_alloc_calls=[pc for pc in range(stack_start,stack_end,4)if original_word(pc)&0xfc000000==0x94000000]
  assert len(stack_alloc_calls)==3,stack_alloc_calls
  stack_stubs=[branch_target(original_word(pc),pc) for pc in stack_alloc_calls]
  wt0_add,wt0_ldr=struct.unpack('<2I',u.mem_read(address(symbols['stretched_widget_type0']),8))
  wt1_add,wt1_ldr=struct.unpack('<2I',u.mem_read(address(symbols['stretched_widget_type1']),8))
  wt0_pool=0x300000+immediate(wt0_add)+immediate(wt0_ldr)
  wt1_pool=0x300000+immediate(wt1_add)+immediate(wt1_ldr)
  cases=[
   ('normal-circular',0.45,False,0,None,'circular',True),
   ('normal-only',1.0,False,0,None,'only',True),
   ('normal-clamped',1.5,False,0,None,'only',True),
   ('masked-large',0.8,True,2,None,'circular',True),
   ('zero-opacity',0.0,False,0,None,'only',False),
   ('nan-opacity',float('nan'),False,0,None,'only',False),
   ('widget-type0',1.0,False,0,0,'only',False),
   ('widget-type1',1.0,False,0,1,'only',False),
   ('unmasked-large',1.0,True,0,None,'only',False),
   ('bad-radius-class',1.0,False,0,None,'bad-class',False),
   ('null-radius-corner',1.0,False,0,None,'null-corner',False),
  ]
  for name,alpha,is_big,big_mask,widget_kind,radius_kind,expect_glass in cases:
   u=setup();fp=u.reg_read(regs[29]);sp=u.reg_read(regs[15])
   custom_paint,ctx,state,widget,tag,br,r0,r1,r2,r3,bad_obj,bg_w,op_w,arr_w,list_w,stack_w=[heap+0x31001+i*0x100 for i in range(16)]
   wt0,wt1,app_type=heap+0x36001,heap+0x36101,heap+0x36201
   q(u,wt0_pool,wt0);q(u,wt1_pool,wt1)
   q(u,fp-0x48,struct.unpack('<Q',struct.pack('<d',alpha))[0])
   q(u,fp-0x28,ctx);w(u,ctx+0xf,state);w(u,state+0xb,widget)
   w(u,state+0x23,nil+(0x20 if is_big else 0x30));w(u,state+0x27,big_mask)
   w(u,widget+0xb,tag);w(u,widget+0xf,br)
   w(u,tag+0x13,wt0 if widget_kind==0 else wt1 if widget_kind==1 else app_type)
   for r,val in [(r0,22.5),(r1,22.5),(r2,22.5),(r3,22.5)]:
    w(u,r-1,(0x276f<<12)|0x500);ds(u,r+7,[val,val])
   w(u,bad_obj-1,(0x1234<<12)|0x500);ds(u,bad_obj+7,[10.0,10.0])
   if radius_kind=='circular':
    corners=[r0,r0,r0,r0]
   elif radius_kind=='only':
    corners=[r0,r1,r2,r3]
   elif radius_kind=='bad-class':
    corners=[r0,r1,r2,bad_obj]
   else:
    corners=[r0,r1,nil,r3]
   for off,c in zip((7,0xb,0xf,0x13),corners):w(u,br+off,c)
   u.reg_write(regs[0],nil+0x30);u.reg_write(regs[1],custom_paint)
   seen=[]
   def stretched_hook(u,pc,size,data):
    if pc==build_bg:
     assert u.reg_read(regs[1])==br and u.reg_read(regs[30])==address(0x1868a48)
     dfp=u.reg_read(regs[29])
     assert qi(u,dfp+8)==address(0x11f875c) and qi(u,dfp-8)==custom_paint and qi(u,dfp-0x10)==nil
     seen.append('bg');u.reg_write(regs[0],bg_w)
    elif pc==opacity_stub:
     assert u.reg_read(regs[30])==address(0x136d32c)
     ofp=u.reg_read(regs[29]);dfp=qi(u,ofp)
     assert qi(u,ofp+8)==address(0x1868a48) and qi(u,ofp-8)==bg_w and qi(u,dfp-0x10)==nil+0x20
     seen.append('opacity');u.reg_write(regs[0],op_w)
    elif pc==stack_stubs[0]:
     assert u.reg_read(regs[30])==stack_alloc_calls[0]+4
     seen.append('array');u.reg_write(regs[0],arr_w)
    elif pc==stack_stubs[1]:
     assert u.reg_read(regs[30])==stack_alloc_calls[1]+4
     seen.append('list');u.reg_write(regs[0],list_w)
    elif pc==stack_stubs[2]:
     assert u.reg_read(regs[30])==stack_alloc_calls[2]+4
     seen.append('stack');u.reg_write(regs[0],stack_w)
    else:return
    u.reg_write(R.UC_ARM64_REG_PC,u.reg_read(regs[30]))
   u.hook_add(UC_HOOK_CODE,stretched_hook)
   u.emu_start(address(0x11f8778),address(0x11f877c),count=2000)
   assert u.reg_read(R.UC_ARM64_REG_PC)==address(0x11f877c),name
   assert wi(u,custom_paint+0x1f)==(nil+0x30)&0xffffffff,name
   assert u.reg_read(regs[29])==fp and u.reg_read(regs[15])==sp,name
   if expect_glass:
    assert seen==['bg','opacity','array','list','stack'],(name,seen)
    assert u.reg_read(regs[1])==stack_w,name
    assert wi(u,op_w+0xb)==bg_w&0xffffffff,name
    assert abs(struct.unpack('<d',u.mem_read(op_w+0xf,8))[0]-min(alpha,1.0))<1e-12,name
    assert wi(u,arr_w+0xf)==op_w&0xffffffff and wi(u,arr_w+0x13)==custom_paint&0xffffffff,name
    assert wi(u,stack_w+0xb)==list_w&0xffffffff,name
   else:
    assert seen==[] and u.reg_read(regs[1])==custom_paint,(name,seen)
  # Verify preview_radius resolves both BorderRadius.circular and BorderRadius.only
  # while preserving x1 on fallback to folder_radius_by_type for ShortcutIconWidget.
  radius_site=address(0x1868758)
  radius_fallback=branch_target(original_word(radius_site),radius_site)
  for rcase,mode,expect_val in [('br-circular','circular',18.0),('br-only','only',22.5),('shortcut-null-key','null-key',None),('shortcut-keyed','keyed',None)]:
   u=setup();fp=u.reg_read(regs[29])
   outer_ctx,inner_ctx,recv,r0,r1,r2,r3,other=[heap+0x31001+i*0x100 for i in range(8)]
   q(u,fp-0x10,inner_ctx);w(u,inner_ctx+0xb,outer_ctx);w(u,outer_ctx+0xf,recv)
   w(u,recv-1,(0x18a7<<12)|0x500)
   for r,val in [(r0,expect_val or 18.0),(r1,18.0),(r2,18.0),(r3,18.0)]:
    w(u,r-1,(0x276f<<12)|0x500);ds(u,r+7,[val,val])
   w(u,other-1,(0x1234<<12)|0x500)
   corners=([r0,r0,r0,r0] if mode=='circular' else [r0,r1,r2,r3] if mode=='only' else [nil,r1,r2,r3] if mode=='null-key' else [r0,other,r2,r3])
   for off,c in zip((7,0xb,0xf,0x13),corners):w(u,recv+off,c)
   u.reg_write(regs[1],2);u.reg_write(regs[30],0x3f0000)
   fell_back=[]
   def radius_hook(u,pc,size,data):
    assert u.reg_read(regs[1])==2,rcase
    fell_back.append(pc);u.reg_write(R.UC_ARM64_REG_D0,struct.unpack('<Q',struct.pack('<d',99.0))[0])
    u.reg_write(R.UC_ARM64_REG_PC,u.reg_read(regs[30]))
   u.hook_add(UC_HOOK_CODE,radius_hook,begin=radius_fallback,end=radius_fallback)
   u.emu_start(address(symbols['preview_radius']),0x3f0000,count=200)
   got=struct.unpack('<d',struct.pack('<Q',u.reg_read(R.UC_ARM64_REG_D0)))[0]
   if expect_val is not None:
    assert not fell_back and abs(got-expect_val)<1e-12,(rcase,fell_back,got)
   else:
    assert fell_back==[radius_fallback] and abs(got-99.0)<1e-12,(rcase,fell_back,got)
  print('PASS stretched icon Hero flight glass, BorderRadius.only/circular, Opacity safepoint, skips:',Path(planpath).name,flush=True)
 print('PASS native relocated viewport/crop, closing marker, vector ABI, compiler store replay:',Path(planpath).name,flush=True)

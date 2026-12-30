import os
"""Build incompatible, ambiguous or migratable ELF fixtures to verify feature isolation."""
from pathlib import Path
import lzma,struct,sys
from inspect_pair import Image
from model import branch_target,immediate
import rename
def rename_range(lo,hi,old,new):
 # Rename one general register consistently, as another register allocation.
 for pc in range(lo,hi,4):
  at=offset(pc);word=struct.unpack_from('<I',raw,at)[0];roles=rename.roles(word);assert roles is not None,hex(pc)
  fields=[shift for bank,shift in roles[0]+roles[1]if bank==rename.GP]
  assert all((word>>shift)&31!=new for shift in fields),hex(pc)
  for shift in fields:
   if (word>>shift)&31==old:word=(word&~(31<<shift))|(new<<shift)
  struct.pack_into('<I',raw,at,word)
image=Image(sys.argv[1]);raw=bytearray(Path(sys.argv[1]).read_bytes());mode=sys.argv[2]
def offset(va):return next(s['p_offset']+va-s['p_vaddr']for s in image.elf.iter_segments()if s['p_type']=='PT_LOAD'and s['p_vaddr']<=va<s['p_vaddr']+s['p_filesz'])
if mode=='core-layout':
 at=offset(0xab1b94);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,(w&~(511<<12))|(0x4b<<12))
elif mode=='scene-view-layout':
 # Only the ceil arm loses the view-ID input (x7). Patching one arm would
 # let the Dart and native snapshot stages disagree.
 pc=0x1a7f22c
 at=offset(pc);word=struct.unpack_from('<I',raw,at)[0]
 bounds=immediate(struct.unpack('<I',image.read(0x1a7ef94,4))[0])
 assert word&0xffe00fff==0xf84003a7
 struct.pack_into('<I',raw,at,(word&~(511<<12))|((bounds&511)<<12))
elif mode=='maml-repaint-layout':
 # A changed compact-map cursor must stop the SF adapter before it reads
 # the repaint registry under the old Dart ABI.
 pc=image.names['_HashVMBase._usedData'][0][0]+4
 word=struct.unpack('<I',image.read(pc,4))[0]
 assert word==0xb8413020
 struct.pack_into('<I',raw,offset(pc),word+(4<<12))
elif mode=='sf-return-layout':
 # Losing the call edge makes the existing-layer exit ambiguous.
 pc=0x1c8979c
 word=struct.unpack('<I',image.read(pc,4))[0]
 reparent='RustLibApiImpl.crateApiRecentsSfAnimAgentSfAnimAgentReparentIconToHome'
 assert branch_target(word,pc)==image.names[reparent][0][0]
 struct.pack_into('<I',raw,offset(pc),0xd503201f)
elif mode=='detached-capture-identity':
 pc=image.names['_getHash'][0][0]+0x48
 assert struct.unpack('<I',image.read(pc,4))[0]==0xc85f7c02
 struct.pack_into('<I',raw,offset(pc),0xd503201f)
elif mode=='workspace-scroll-layout':
 pc=image.names['MamlVisibilitySignals.setScrolling'][0][0]+20
 assert struct.unpack('<I',image.read(pc,4))[0]==0xf81e83a2
 struct.pack_into('<I',raw,offset(pc),0xd503201f)
elif mode=='material-scene-layout':
 start,size,_=image.names['SceneAnimationSignalType._enumToString'][0]
 pc,=[pc for pc in range(start,start+size,4) if struct.unpack('<I',image.read(pc,4))[0]==0xb840f022]
 struct.pack_into('<I',raw,offset(pc),0xb8413022)
elif mode=='badge-layout':
 at=offset(0x188ce08);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,(w&~(511<<12))|(0x2f<<12))
elif mode=='badge-paint-layout':
 # Move Paint._data inverted-alpha float store from +0x10 to +0x14; must disable group 32.
 at=offset(0x99521c);w=struct.unpack_from('<I',raw,at)[0];assert w==0x91004040,hex(w)
 struct.pack_into('<I',raw,at,0x91005040)
elif mode=='badge-stateful':
 # Simulate 1675's MessageDecorationBox -> StatefulWidget refactor: rename
 # MessageDecorationBox._buildDecoration and remove its Color.withAlpha call.
 at=offset(0x1592d54);w=struct.unpack_from('<I',raw,at)[0]
 assert (w&0xfc000000)==0x94000000 and branch_target(w,0x1592d54)==image.names['Color.withAlpha'][0][0]
 struct.pack_into('<I',raw,at,0xd503201f)
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
 old_bytes=b'MessageDecorationBox._buildDecoration\0'
 new_bytes=b'_MessageDecorationBoxState._buildDecoration\0'
 for i in range(shnum):
  sa=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,sa)
  if s[1]!=2:continue
  str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
  strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
  symtab=bytearray(inner[s[4]:s[4]+s[5]])
  found=False
  for n in range(0,len(symtab),24):
   st_name=struct.unpack_from('<I',symtab,n)[0]
   end=strtab.index(0,st_name)
   if bytes(strtab[st_name:end+1])==old_bytes:
    struct.pack_into('<I',symtab,n,len(strtab));strtab.extend(new_bytes);found=True;break
  assert found
  sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
  str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
  struct.pack_into('<QQ',inner,sa+24,sym_off,len(symtab))
  struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
  break
 compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='widget-layout':
 pc=0xcd39a4;target=branch_target(struct.unpack('<I',image.read(pc,4))[0],pc);at=offset(target);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,w^(0x10<<5))
elif mode=='icon-layout':
 frame=image.names['ImageFilterGroup.processAll'][0][0]+8
 at=offset(frame);word=struct.unpack_from('<I',raw,at)[0]
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(0x168<<10))
elif mode=='preview-layout':
 # Preview and large icon glass fabricate buildDesktopIcon's frame; its size
 # is adapter ABI.
 frame=image.names['ShortcutIconWidget.buildDesktopIcon'][0][0]+8
 at=offset(frame);word=struct.unpack_from('<I',raw,at)[0];assert word&0xffc003ff==0xd10001ef
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(0x78<<10))
elif mode=='engine-layout':
 at=offset(0xc2fc28);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,(w&~(4095<<10))|(4<<10))
elif mode=='maml-outlined-move':
 # Another build numbers the outlined register save differently. Copy it
 # over an unrelated outlined helper and retarget parse_dom's prologue call.
 call=0x5182e8;helper=branch_target(struct.unpack('<I',image.read(call,4))[0],call)
 assert helper==0x5e7230 and image.read(call-4,4)==bytes.fromhex('fd7bbaa9')
 moved=0x5e6a94;assert image.owner(moved)[0]==moved and image.owner(moved)[1]>=28
 raw[offset(moved):offset(moved)+28]=image.read(helper,28)
 struct.pack_into('<I',raw,offset(call),0x94000000|(((moved-call)>>2)&0x3ffffff))
 raw[offset(helper):offset(helper)+28]=b'\x1f\x20\x03\xd5'*7
elif mode=='preview-renamed':
 # _buildIconItem keeps its closure context in another register. The context
 # layout and every adapter-facing value are unchanged.
 assert struct.unpack('<I',image.read(0x155ff58,4))[0]==0xaa0003e4
 rename_range(0x155ff58,0x156000c,4,9)
elif mode=='preview-patch-renamed':
 # The preview pair join reloads the receiver into another register (x4 -> x9).
 # Semantic join replay adapts to the renamed register without losing group 256.
 assert struct.unpack('<I',image.read(0x156014c,4))[0]==0xf85f83a4
 rename_range(0x156014c,0x156017c,4,9)
elif mode=='preview-1675-layout':
 # Simulate 1675's FolderPreviewIcon._buildIconItem: pair path moves return
 # widget x0 -> x2 before joining (alt arm sets x2), default join moves x0 -> x3.
 assert struct.unpack('<5I',image.read(0x156013c,20))==(0xf954eb64,0x9400087b,0x14000002,0xaa0103e0,0xf85f83a4)
 struct.pack_into('<4I',raw,offset(0x156013c),0x9400087c,0xaa0003e2,0x14000002,0xaa0103e2)
 assert struct.unpack('<I',image.read(0x156055c,4))[0]==0xaa0003e1
 struct.pack_into('<I',raw,offset(0x156055c),0xaa0003e3)
elif mode=='preview-pair-skipped':
 # Corrupting only the pair join must skip pair wrapping while keeping default
 # folder preview glass and all other feature groups active.
 assert struct.unpack('<I',image.read(0x156014c,4))[0]==0xf85f83a4
 struct.pack_into('<I',raw,offset(0x156014c),0xf84080a4) # ldur x4, [x5, #8]
elif mode=='preview-join-invalid':
 # Corrupting the required default join to read a clobbered register (x5)
 # must disable preview glass and its dependents (256 | 512 | 1024).
 assert struct.unpack('<I',image.read(0x156055c,4))[0]==0xaa0003e1
 struct.pack_into('<I',raw,offset(0x156055c),0xf84080a4) # ldur x4, [x5, #8]
elif mode=='preview-frame-grown':
 # A larger _buildIconItem frame; adapters resume at its own return PCs and
 # read only its argument slots.
 at=offset(0x155ff0c);word=struct.unpack_from('<I',raw,at)[0];assert word==0xd101a1ef
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(0x78<<10))
elif mode in ('sf-helper-split','sf-near-return','sf-owner-mismatch','sf-shared','sf-shared-invalid','widget-outlined'):
 def split_debug_symbol(old_name,split_va,new_name):
  debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
  shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
  old_bytes=old_name.encode()+b'\0';new_bytes=new_name.encode()+b'\0'
  for i in range(shnum):
   at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
   if s[1]!=2:continue
   str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
   strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
   symtab=bytearray(inner[s[4]:s[4]+s[5]])
   hits=[]
   for n in range(0,len(symtab),24):
    st_name,st_info,st_other,st_shndx,st_value,st_size=struct.unpack_from('<IBBHQQ',symtab,n)
    end=strtab.index(0,st_name)
    if bytes(strtab[st_name:end+1])==old_bytes:hits.append((n,st_info,st_other,st_shndx,st_value,st_size))
   assert len(hits)==1,(old_name,hits)
   n,st_info,st_other,st_shndx,st_value,st_size=hits[0]
   assert st_value<split_va<st_value+st_size
   struct.pack_into('<Q',symtab,n+16,split_va-st_value)
   symtab.extend(struct.pack('<IBBHQQ',len(strtab),(st_info&0xf)|0x10,st_other,st_shndx,split_va,st_value+st_size-split_va))
   strtab.extend(new_bytes)
   sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
   str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
   struct.pack_into('<QQ',inner,at+24,sym_off,len(symtab))
   struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
   break
  compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
  outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
 def patch_words(edits):
  for pc,expected,replacement in edits:
   at=offset(pc);word=struct.unpack_from('<I',raw,at)[0];assert word==expected,(hex(pc),hex(word),hex(expected))
   struct.pack_into('<I',raw,at,replacement)
 if mode=='widget-outlined':
  # Move the hint unbox into a direct wrapper callee. A nested text
  # helper also contains an unrelated unbox with identical channel shifts.
  name='_FlutterTextViewState._buildTextContent'
  start=image.names[name][0][0];inner=start+0x80
  split_debug_symbol(name,inner,name+'Inner')
  struct.pack_into('<I',raw,offset(start+12),0x94000000|((inner-start-12)//4))
 elif mode in ('sf-shared','sf-shared-invalid'):
  # Synthesize both callers of an outlined nullable controller lookup.
  # The short frame returns through a context, the long frame reloads
  # the model directly. Neither uses the old inline tag dispatch.
  getter='ShortcutIconGetxController.tryGet'
  get=image.names[getter][0][0];helper=get+64
  split_debug_symbol(getter,helper,'SfAnimIconCapture.findIconController')
  def call(pc,target):return 0x94000000|(((target-pc)//4)&0x3ffffff)
  def emit(pc,*words):struct.pack_into('<'+'I'*len(words),raw,offset(pc),*words)
  emit(helper,call(helper,image.names['AllAppGridItem.getTagForAllApp'][0][0]),0xaa0003e1,call(helper+8,get),0xd65f03c0)
  emit(0x1b4829c,call(0x1b4829c,helper),0xf81e03a0,0x6b16001f,0x54001160,
       0xf85e83a2,0xb840f041,0x8b1c8021,0xf8417023,0xf100207f)
  emit(0x1b482c8,0xb8716801)
  emit(0x1c89bc8,0xd503201f)
  emit(0x1c89c18,call(0x1c89c18,helper),0x928025f1,0xf8316ba0,0x6b16001f,0x54001960,
       0x928023f1,0xf8716ba2,0xf8417041,0xf100203f)
  emit(0x1c89c44,0xb8716801)
  if mode=='sf-shared-invalid':
   # Corrupt only one controller spill. Never read an unrelated frame slot.
   emit(0x1c89c20,0xf8316ba3)
 elif mode=='sf-helper-split':
  split_debug_symbol('SfWindowAnimImplementor.prepareIconLayers',0x1c89b70,'SfWindowAnimImplementor._extractedCaptureHelper')
  patch_words([
   (0x1c89c2c,0x928024f1,0x928025f1),
   (0x1c8a2b0,0x928025f1,0x928022f1),
   (0x1b482b4,0xf81e83a2,0xf81e03a2),
   (0x155ff60,0xf81c03a4,0xf81b83a4),
  ])
 elif mode=='sf-near-return':
  patch_words([
   (0x1c897a0,0x928029f1,0xf85d03a2),(0x1c897a4,0xf8716ba2,0x17ffffdb),(0x1c897a8,0x17ffffda,0xd503201f),
   (0x1c899f0,0x928022f1,0xd503201f),(0x1c899f4,0xf8716ba1,0xf85f03a1),
   (0x1c899fc,0x928023f1,0xf85e83a0),(0x1c89a00,0xf8716ba0,0x372001c0),
   (0x1c89a04,0x372001a0,0xf85f03a1),(0x1c89a08,0x928022f1,0xf85e03a2),(0x1c89a0c,0xf8716ba1,0x940005e7),
   (0x1c89a10,0x928024f1,0xd503201f),(0x1c89a14,0xf8716ba2,0xd503201f),(0x1c89a18,0x940005e4,0xd503201f),
   (0x1c89658,0x928022f1,0xf85f03a1),(0x1c8965c,0xf8716ba1,0xf85d03a3),
   (0x1c89660,0x928025f1,0xd503201f),(0x1c89664,0xf8716ba0,0xd503201f),
   (0x1c896d8,0x928022f1,0xf85f03a2),(0x1c896dc,0xf8716ba2,0xd503201f),
   (0x1c8a2b0,0x928025f1,0xd503201f),(0x1c8a2b4,0xf8716ba2,0xf85d03a5),(0x1c8a2b8,0xb8407041,0xb84070a1),
  ])
 else:
  split_debug_symbol('SfWindowAnimImplementor.prepareIconLayers',0x1c8a100,'SfWindowAnimImplementor._splitMamlLookup')
elif mode=='maml-rebuilt-prologue':
 # A rebuilt library: Rust v0 crate hashes change, and the argument moves
 # after parse_dom's frame setup are outlined into a helper, which shifts the
 # remaining setup. The replayed entry (frame push, register save call) stays.
 entry=0x5182e4;setup=entry+12
 assert image.read(entry,12)==bytes.fromhex('fd7bbaa9d23b0394ff430fd1')
 moves=struct.unpack('<6I',image.read(setup,24))
 assert moves==(0xaa0103f4,0xaa0003f7,0x9100c3e0,0xaa0203e1,0xaa0203f3,0x9102a3f8)
 helper=0x5e6ae0;assert image.owner(helper)[0]==helper and image.owner(helper)[1]>=16
 raw[offset(helper):offset(helper)+16]=struct.pack('<4I',moves[0],moves[1],moves[5],0xd65f03c0)
 call=0x94000000|(((helper-setup)>>2)&0x3ffffff)
 raw[offset(setup):offset(setup)+24]=struct.pack('<6I',call,moves[2],moves[3],moves[4],0xd503201f,0xd503201f)
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=lzma.decompress(debug.data())
 old,new=b'Csa8pYFhUVu20_',b'Cs6cyGIkCd63u_';assert old in inner and new not in inner
 compressed=lzma.compress(inner.replace(old,new));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='context-slot-shift':
 # An engine build with inserted virtual methods in impeller::Context and
 # impeller::BlitPass. The resolver must carry all four moved slots to the GPU copy.
 for pc in (0xc53f20,0x6d4d18,0xc68a6c,0xc68a7c):
  at=offset(pc);word=struct.unpack_from('<I',raw,at)[0]
  assert (word&0xffc00000)==0xf9400000,hex(pc)
  struct.pack_into('<I',raw,at,word+(1<<10))
elif mode=='engine-rebuilt':
 # Simulate a rebuilt C++ engine: x29 reallocated (no FP), stack frame slots
 # shifted, repeated shared_ptr release renamed across ldar, hooked prologue
 # frame changed, DisplayListToTexture/QueryGlassCache C++ parameters appended,
 # FrameInfo upload size moved earlier, and OverlayTrackerLayer registers renamed.
 def shift_sp_loads(lo,hi,delta_bytes):
  for pc in range(lo,hi,4):
   at=offset(pc);w=struct.unpack_from('<I',raw,at)[0]
   rn=(w>>5)&31
   if rn!=31:continue
   if (w&0x3b000000)==0x39000000:
    scale=4 if ((w&(1<<26)) and (w&(1<<23))) else (w>>30)
    if delta_bytes%(1<<scale)==0:
     imm=((w>>10)&4095)+(delta_bytes>>scale)
     struct.pack_into('<I',raw,at,(w&~(4095<<10))|(imm<<10))
   elif (w&0x3a000000)==0x28000000:
    v=(w>>26)&1;opc=(w>>30)&3;scale=(2+opc)if v else(2+(opc>>1))
    if delta_bytes%(1<<scale)==0:
     imm=(((w>>15)&127)+(delta_bytes>>scale))&127
     struct.pack_into('<I',raw,at,(w&~(127<<15))|(imm<<15))
 shift_sp_loads(0xc39d24,0xc39d78,16)
 shift_sp_loads(0xc53ef8,0xc53f4c,16)
 rename_range(0xc39d4c,0xc39d78,29,27)
 rename_range(0xc39dbc,0xc39de4,29,28)
 rename_range(0xc39734,0xc39750,23,24)
 # Change AcquireGlassBlurTextures prologue frame size (SymbolEntry stays valid).
 acq=image.names['_ZN8impeller6Canvas24AcquireGlassBlurTexturesEPKN7flutter18DlGlassImageFilterERKNS_5TRectIfEENSt3_fl8optionalImEEfRNS_18MiGlassCacheResultEb'][0][0]
 for pc in range(acq,acq+40,4):
  w=struct.unpack_from('<I',raw,offset(pc))[0]
  if (w&0xff8003ff)==0xd10003ff:
   struct.pack_into('<I',raw,offset(pc),w+(1<<10));break
 # Swap the two instructions before HostBuffer::Emplace in MiGlassContents::Render
 # so mov w3, #0xc0 is no longer at fixed pc-24.
 a0,a1=offset(0xd5dc9c),offset(0xd5dca0)
 w0,w1=struct.unpack_from('<2I',raw,a0);assert w1==0x52801803
 struct.pack_into('<2I',raw,a0,w1,w0)
 # Rename x8->x9 in OverlayTrackerLayer::Paint.
 paint=image.names['_ZNK7flutter19OverlayTrackerLayer5PaintERNS_12PaintContextE'][0][0]
 rename_range(paint,paint+28,8,9)
 # Append C++ parameters to non-hooked DisplayListToTexture & QueryGlassCache.
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 old1=b'_ZN8impeller20DisplayListToTextureERK5sk_spIN7flutter11DisplayListEENS_5TSizeIlEERNS_11AiksContextEbbbNSt3_fl17basic_string_viewIcNSA_11char_traitsIcEEEENS_12RenderTarget10ColorGamutERKNS_6MatrixES7_\0'
 new1=b'_ZN8impeller20DisplayListToTextureERK5sk_spIN7flutter11DisplayListEENS_5TSizeIlEERNS_11AiksContextEbbbNSt3_fl17basic_string_viewIcNSA_11char_traitsIcEEEENS_12RenderTarget10ColorGamutERKNS_6MatrixES7_Pl\0'
 old2=b'_ZN8impeller19MiGlassFilterHelper15QueryGlassCacheEPKN7flutter18DlGlassImageFilterERKNS_14ContentContextERKNS_5TRectIfEENSt3_fl8optionalImEERKNS_19MiGlassBlurCacheKeyERKNS_6MatrixEb\0'
 new2=b'_ZN8impeller19MiGlassFilterHelper15QueryGlassCacheEPKN7flutter18DlGlassImageFilterERKNS_14ContentContextERKNS_5TRectIfEENSt3_fl8optionalImEERKNS_19MiGlassBlurCacheKeyERKNS_6MatrixEbf\0'
 assert old1 in inner and old2 in inner
 # Append new names to .strtab and update symbol st_name entries cleanly.
 shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
 for i in range(shnum):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
  strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
  symtab=bytearray(inner[s[4]:s[4]+s[5]])
  replaced=0
  for n in range(0,len(symtab),24):
   st_name=struct.unpack_from('<I',symtab,n)[0]
   end=strtab.index(0,st_name);name=bytes(strtab[st_name:end+1])
   if name==old1:
    struct.pack_into('<I',symtab,n,len(strtab));strtab.extend(new1);replaced+=1
   elif name==old2:
    struct.pack_into('<I',symtab,n,len(strtab));strtab.extend(new2);replaced+=1
  assert replaced==2
  sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
  str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
  struct.pack_into('<QQ',inner,at+24,sym_off,len(symtab))
  struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
  break
 compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='engine-hook-signature':
 # A hooked C++ entry point changed its parameter list: SymbolEntry must not
 # fall back to path-only matching because calling/hooking it would mismatch ABI.
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 old=b'_ZN8impeller6Canvas17DrawHyperMaterialEPKN7flutter13DlImageFilterERKNS_5TRectIfEERKNSt3_fl8optionalIS6_EENSA_IlEENSA_ImEEf\0'
 new=b'_ZN8impeller6Canvas17DrawHyperMaterialEPKN7flutter13DlImageFilterERKNS_5TRectIfEERKNSt3_fl8optionalIS6_EENSA_IlEENSA_ImEEfi\0'
 assert old in inner
 shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
 for i in range(shnum):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
  strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
  symtab=bytearray(inner[s[4]:s[4]+s[5]])
  for n in range(0,len(symtab),24):
   st_name=struct.unpack_from('<I',symtab,n)[0]
   end=strtab.index(0,st_name)
   if bytes(strtab[st_name:end+1])==old:
    struct.pack_into('<I',symtab,n,len(strtab));strtab.extend(new);break
  sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
  str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
  struct.pack_into('<QQ',inner,at+24,sym_off,len(symtab))
  struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
  break
 compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='engine-consensus-conflict':
 # Two inlined shared_ptr releases match under renaming, but disagree on the
 # vtable slot immediate: consensus must reject the ambiguity and disable group 2.
 rename_range(0xc39734,0xc39750,23,24)
 rename_range(0xc397a4,0xc397c0,23,24)
 at=offset(0xc397b0);w=struct.unpack_from('<I',raw,at)[0]
 assert (w&0xffc003ff)==0xf9400108 and immediate(w)==0x10
 struct.pack_into('<I',raw,at,w+(1<<10))
elif mode=='engine-glass-evolved':
 # Simulate OS4.0.100+ MiGlass evolution: MiGlassContents screen_matrix moves
 # from +0x188 to aligned +0x190 (direct ldp without add), and MiGlassCache
 # TryGet / TryGetTinted append by-value scalar integer flags in x5..x7.
 for base_pc in (0xd5cd40,0xd5d6d4):
  at=offset(base_pc)
  assert struct.unpack_from('<5I',raw,at)==(0x910622ba,0xad400740,0xad0206e0,0xad410b40,0xad030ae0),hex(base_pc)
  struct.pack_into('<5I',raw,at,0xd503201f,0xad4c86a0,0xad0206e0,0xad4d8aa0,0xad030ae0)
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 old1=b'_ZN8impeller12MiGlassCache6TryGetERKNS_19MiGlassBlurCacheKeyERKNS_5TRectIfEEPNS0_14BlurCacheEntryEPb\0'
 new1=b'_ZN8impeller12MiGlassCache6TryGetERKNS_19MiGlassBlurCacheKeyERKNS_5TRectIfEEPNS0_14BlurCacheEntryEPbb\0'
 old2=b'_ZN8impeller12MiGlassCache12TryGetTintedERKNS_19MiGlassBlurCacheKeyERKNS_17MiGlassTintConfigEjPNSt3_fl10shared_ptrINS_7TextureEEE\0'
 new2=b'_ZN8impeller12MiGlassCache12TryGetTintedERKNS_19MiGlassBlurCacheKeyERKNS_17MiGlassTintConfigEjPNSt3_fl10shared_ptrINS_7TextureEEEbi\0'
 assert old1 in inner and old2 in inner
 shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
 for i in range(shnum):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
  strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
  symtab=bytearray(inner[s[4]:s[4]+s[5]])
  replaced=0
  for n in range(0,len(symtab),24):
   st_name=struct.unpack_from('<I',symtab,n)[0]
   end=strtab.index(0,st_name);name=bytes(strtab[st_name:end+1])
   if name==old1:
    struct.pack_into('<I',symtab,n,len(strtab));strtab.extend(new1);replaced+=1
   elif name==old2:
    struct.pack_into('<I',symtab,n,len(strtab));strtab.extend(new2);replaced+=1
  assert replaced==2
  sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
  str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
  struct.pack_into('<QQ',inner,at+24,sym_off,len(symtab))
  struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
  break
 compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='engine-try-get-non-scalar':
 # Appending a pointer (out-param) to MiGlassCache::TryGet must be rejected so
 # skipping the original call cannot leave an out-parameter uninitialized.
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 old=b'_ZN8impeller12MiGlassCache6TryGetERKNS_19MiGlassBlurCacheKeyERKNS_5TRectIfEEPNS0_14BlurCacheEntryEPb\0'
 new=b'_ZN8impeller12MiGlassCache6TryGetERKNS_19MiGlassBlurCacheKeyERKNS_5TRectIfEEPNS0_14BlurCacheEntryEPbPb\0'
 assert old in inner
 shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
 for i in range(shnum):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
  strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
  symtab=bytearray(inner[s[4]:s[4]+s[5]])
  for n in range(0,len(symtab),24):
   st_name=struct.unpack_from('<I',symtab,n)[0]
   end=strtab.index(0,st_name)
   if bytes(strtab[st_name:end+1])==old:
    struct.pack_into('<I',symtab,n,len(strtab));strtab.extend(new);break
  sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
  str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
  struct.pack_into('<QQ',inner,at+24,sym_off,len(symtab))
  struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
  break
 compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='frame-info-matrix-offset':
 # Move FrameInfo's screen matrix store from +0x40 to +0x80: material_frame_info
 # must detect the destination layout change and disable group 2.
 at=offset(0xd5cd48);word=struct.unpack_from('<I',raw,at)[0]
 assert word==0xad0206e0,hex(word)
 struct.pack_into('<I',raw,at,0xad0406e0)
elif mode=='frame-info-layout':
 at=offset(0xd5dca0);word=struct.unpack_from('<I',raw,at)[0]
 assert immediate(word)==192
 struct.pack_into('<I',raw,at,word+(16<<5))
elif mode=='glass-cache-layout':
 at=offset(0xd557e0);word=struct.unpack_from('<I',raw,at)[0]
 assert word&0xffc003ff==0xf9400049 and immediate(word)==8
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(2<<10))
elif mode=='ambiguous':
 old=0xab1878;new=0xbf6a6c;raw[offset(new):offset(new)+36]=image.read(old,36)
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 shoff=struct.unpack_from('<Q',inner,40)[0];count=struct.unpack_from('<H',inner,60)[0]
 for i in range(count):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  table=bytearray(inner[s[4]:s[4]+s[5]])
  entry=next(bytearray(table[n:n+24])for n in range(0,len(table),24)if struct.unpack_from('<Q',table,n+8)[0]==old)
  struct.pack_into('<Q',entry,8,new);table.extend(entry);new_offset=(len(inner)+7)&-8;inner.extend(b'\0'*(new_offset-len(inner)));inner.extend(table);struct.pack_into('<QQ',inner,at+24,new_offset,len(table));break
 compressed=lzma.compress(inner);new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='render-themed-inlined':
 # Dart inlines filterGroup.isNotEmpty and reuses x0 for processAll's x1.
 expected=(0xaa0003e1,0x97bc1d9d,0x37200360,0x928025f1,0xf8716ba1)
 assert struct.unpack_from('<5I',raw,offset(0x1a2560c))==expected
 struct.pack_into('<5I',raw,offset(0x1a2560c),0xb8407001,0x8b1c8021,0xb840b022,0x34000342,0xaa0003e1)
elif mode=='render-themed-guard':
 # Breaking the null guard in renderThemed must disable HG_ICON_STYLE and its dependents.
 assert struct.unpack_from('<I',raw,offset(0x1a25604))[0]==0x6b16001f
 struct.pack_into('<I',raw,offset(0x1a25604),0x6b16003f)
elif mode in ('scope-close-relabeled','widget-relabeled'):
 # An unrelated named function now precedes the anonymous closure.
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
 for i in range(shnum):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
  strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
  symtab=bytearray(inner[s[4]:s[4]+s[5]])
  ref_shndx=next(struct.unpack_from('<H',symtab,n+6)[0]for n in range(0,len(symtab),24)if struct.unpack_from('<Q',symtab,n+8)[0]==0x1c88608)
  label=0x1588150 if mode=='widget-relabeled' else 0x1c886e0
  symtab.extend(struct.pack('<IBBHQQ',len(strtab),0x12,0,ref_shndx,label,0x34))
  strtab.extend(b'SfAnimStrategy.dispose\0')
  sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
  str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
  struct.pack_into('<QQ',inner,at+24,sym_off,len(symtab))
  struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
  break
 compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode in ('large-icon-clip-split','large-icon-clip-layout'):
 # Extract Radius/BorderRadius/ClipRRect out of _buildLargeIconSized into a
 # cross-class direct callee helper with swapped x0/x1 and shifted stack slots.
 src=0x18681dc;dst=0xbf6a6c;nwords=24
 body=list(struct.unpack_from(f'<{nwords}I',raw,offset(src)))
 for k,w in enumerate(body):
  if (w&0xfc000000)==0x94000000:
   tgt=branch_target(w,src+k*4)
   body[k]=0x94000000|(((tgt-(dst+k*4))>>2)&0x3ffffff)
 # Mirror 1029's register swap and stack-slot shift in the ClipRRect sequence.
 body[1]=(body[1]&~(511<<12))|((-0x20&511)<<12)
 body[2]=(body[2]&~(511<<12))|((-0x10&511)<<12)
 body[14]=0xd503201f  # drop mov x1, x0
 for k in range(15,24):
  w=body[k]
  for sh in (0,5):
   reg=(w>>sh)&31
   if reg==0:w=(w&~(31<<sh))|(1<<sh)
   elif reg==1:w=(w&~(31<<sh))|(0<<sh)
  body[k]=w
 body[15]=(body[15]&~(511<<12))|((-0x18&511)<<12)
 body[22]=(body[22]&~(511<<12))|((-8&511)<<12)
 if mode=='large-icon-clip-layout':
  # Corrupt ClipRRect.borderRadius offset (+0xf -> +0x13); must disable group 512.
  assert immediate(body[16])==0xf
  body[16]=(body[16]&~(511<<12))|(0x13<<12)
 struct.pack_into(f'<{nwords}I',raw,offset(dst),*body)
 struct.pack_into('<I',raw,offset(src),0x94000000|(((dst-src)>>2)&0x3ffffff))
 for k in range(1,nwords):struct.pack_into('<I',raw,offset(src+k*4),0xd503201f)
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 shoff=struct.unpack_from('<Q',inner,40)[0];shnum=struct.unpack_from('<H',inner,60)[0]
 for i in range(shnum):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  str_sh=struct.unpack_from('<IIQQQQIIQQ',inner,shoff+s[6]*64)
  strtab=bytearray(inner[str_sh[4]:str_sh[4]+str_sh[5]])
  symtab=bytearray(inner[s[4]:s[4]+s[5]])
  for n in range(0,len(symtab),24):
   if struct.unpack_from('<Q',symtab,n+8)[0]==dst:
    struct.pack_into('<I',symtab,n,len(strtab))
    struct.pack_into('<Q',symtab,n+16,nwords*4)
    strtab.extend(b'BigIconDesktopStyle.clipShape\0')
    break
  else:
   ref_shndx=next(struct.unpack_from('<H',symtab,n+6)[0]for n in range(0,len(symtab),24)if struct.unpack_from('<Q',symtab,n+8)[0]==0x1868170)
   symtab.extend(struct.pack('<IBBHQQ',len(strtab),0x12,0,ref_shndx,dst,nwords*4))
   strtab.extend(b'BigIconDesktopStyle.clipShape\0')
  sym_off=(len(inner)+7)&-8;inner.extend(b'\0'*(sym_off-len(inner)));inner.extend(symtab)
  str_off=(len(inner)+7)&-8;inner.extend(b'\0'*(str_off-len(inner)));inner.extend(strtab)
  struct.pack_into('<QQ',inner,at+24,sym_off,len(symtab))
  struct.pack_into('<QQ',inner,shoff+s[6]*64+24,str_off,len(strtab))
  break
 compressed=lzma.compress(bytes(inner));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='stretched-icon-layout':
 # Stretched icon flights fabricate _AnimatedIndicatorWrapperState.build's
 # Opacity frame; a changed frame size must disable only group 1024.
 frame=image.names['_AnimatedIndicatorWrapperState.build'][0][0]+8
 at=offset(frame);word=struct.unpack_from('<I',raw,at)[0];assert word&0xffc003ff==0xd10001ef
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(0x20<<10))
elif mode=='sf-eligible-spilled':
 # Simulate 1052's isSfEligibleIcon: class-id spill before the early range
 # check, longer guard after tbnz, wider class range (#0xc), and class-id
 # reload at the irregular-icon join block.
 assert struct.unpack_from('<I',raw,offset(0xeb92f4))[0]==0xd34c7c21
 struct.pack_into('<I',raw,offset(0xeb92f4),0xf81f83a1) # stur x1, [x29, #-8]
 assert struct.unpack_from('<I',raw,offset(0xeb930c))[0]==0x372000a2
 struct.pack_into('<I',raw,offset(0xeb930c),0x372000c2) # tbnz w2, #4, +0x18
 body=list(struct.unpack_from('<6I',raw,offset(0xeb93b8)))
 assert body[1]==0xf1002e1f and (body[4]&0xfc000000)==0x94000000
 body[1]=0xf100321f # cmp x16, #0xc
 body[4]=0x94000000|(((branch_target(body[4],0xeb93c8)-0xeb93cc)>>2)&0x3ffffff)
 struct.pack_into('<7I',raw,offset(0xeb93b8),0xf85f83a1,*body) # ldur x1, [x29, #-8] + shifted guard
else:raise ValueError(mode)
Path(sys.argv[3]).write_bytes(raw);print('Created',mode,'feature isolation fixture',flush=True)

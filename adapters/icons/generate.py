import os
import json,subprocess,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.build_env import CLANG
TOOL=CLANG
elf=HERE/'processor.elf'
subprocess.run([str(TOOL),'-Oz','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables','-mgeneral-regs-only','-ffunction-sections','-nostdlib','-static',f'-Wl,-T,{HERE / "layout.ld"},-e,entry,--build-id=none',str(HERE/'entry.S'),str(HERE/'mask.c'),'-o',str(elf)],check=True)
e=ELFFile(elf.open('rb'));code=e.get_section_by_name('.text').data()
assert len(code)+16<=0x484
helper=e.get_section_by_name('.text.helper').data()
assert len(helper)<=812
assert all(s.num_relocations()==0 for s in e.iter_sections() if s['sh_type'] in ('SHT_REL','SHT_RELA'))
baseline=json.loads((ROOT/'baseline-profile.json').read_text())
profile=dict(scope=baseline['scope'],patches=[])
source=Path(os.environ.get('HYPERGLASS_REFERENCE_DIR',ROOT.parent/'fixtures/reference'))/'launcher-801030308/libapp.so'
image=ELFFile(source.open('rb'))
def read(va,n):
 for s in image.iter_segments():
  if s['p_type']=='PT_LOAD' and s['p_vaddr']<=va and va+n<=s['p_vaddr']+s['p_filesz']:
   image.stream.seek(s['p_offset']+va-s['p_vaddr']);return image.stream.read(n)
 raise ValueError(hex(va))
def patch(va,code,reason):
 profile['patches'].append(dict(vaddr=f'{va:x}',expected=read(va,len(code)).hex(),replacement=code.hex(),reason=reason))
def branch(at,to,link=False):return struct.pack('<I',(0x94000000 if link else 0x14000000)|(((to-at)//4)&0x3ffffff))
# Foregrounds are normalized once during image creation; MAML has its own
# content transform. Keep the original disabled-app filter policy so every
# visible icon does not introduce a redundant offscreen ColorFilter layer.
for row in baseline['patches']:patch(int(row['vaddr'],16),bytes.fromhex(row['replacement']),row['reason'])
# Desktop shortcuts receive the glass through the folder-drop background, which
# the original skips for items whose container is a folder. Folder items keep
# the same glass as every other shortcut.
word=struct.unpack('<I',read(0x1868a18,4))[0];assert word&0xff00001f==0x5400000d
patch(0x1868a18,branch(0x1868a18,0x1868a18+(((word>>5)&0x7ffff)^0x40000)*4-0x100000),'ShortcutIconWidget: include native glass background for folder items')
patch(0x1a25604,branch(0x1a25604,0x1a25618),'Normalize themed icon output with or without theme filters')
patch(0x1a28e44,branch(0x1a28e44,0x1a28eb0),'Skip optional receiver metadata for normalized processing')
patch(0x1a28eb0,struct.pack('<III',0xaa1603e2,0x928025f1,0xf8316ba2)+branch(0x1a28ebc,0x1a28f08),'Initialize the saved filter-list slot to Dart null before async pixel extraction')
patch(0x1a29030,branch(0x1a29030,0x20078c4,True),'Produce a normalized white foreground mask from premultiplied RGBA')
patch(0x1a29034,branch(0x1a29034,0x1a29734),'Proceed directly to original premultiplication and image upload')
word=struct.unpack('<I',read(0x1a2518c,4))[0];assert word&0x7e000000==0x36000000
patch(0x1a2518c,branch(0x1a2518c,0x1a2518c+((((word>>5)&0x3fff)^0x2000)-0x2000)*4),'Use the existing themed renderer and async safepoints for default icons as well')
patch(0x1a25688,struct.pack('<IIII',0x928029f1,0xf8316ba2,0x928028f1,0xf8316bb6)+branch(0x1a25698,0x1a258f8),'Return the normalized image through original cleanup; omit theme background recomposition')
# Theme large icons are decoded by MamlIconsHelper.getLargeIconImage, which
# never reaches IconComposer. Its last awaited call composes the work-profile
# badge; that call site and its await run the image through the normalized
# ImageFilterGroup.processAll at its own size (the themed renderer would scale
# it to the one-cell icon size). The patched processAll ignores its receiver
# (default icons pass null); large icons pass the image itself, which marks
# them for the processor.
assert read(0x1c36dc0,12)==struct.pack('<III',0xf85f03a1,0xaa0003e2,0x9400000a)
patch(0x1c36d84,branch(0x1c36d84,0x1c36dc0),'Large icons: normalize the final image at the awaited badge composition')
patch(0x1c36dc0,struct.pack('<II',0xf85f03a1,0xaa0103e2)+branch(0x1c36dc8,0x1a28de4,True),'Large icons: normalize the decoded image through ImageFilterGroup.processAll at its own size')
profile['scope']='Runtime color-distance foreground normalization over native glass; Launcher 801030308'
(HERE/'profile.json').write_text(json.dumps(profile,indent=2)+'\n')
(HERE/'patches.txt').write_text(''.join(f"{p['vaddr']} {p['expected']} {p['replacement']}\n" for p in profile['patches']))
print('processor',len(code),'bytes; profile',len(profile['patches']),'sites')

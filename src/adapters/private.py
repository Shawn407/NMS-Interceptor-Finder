"""Local bridge. The isolated process never receives a path, fixture or expected seed."""
from base64 import b64decode
from colorsys import rgb_to_hsv
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import cached_property
import json
from math import isfinite
from pathlib import Path
from struct import unpack
from . import process as worker_tree
from threading import Lock

from .region import check_proof
from .installation import find_game, verify_build, BUILD, BANKS


class Private:
    name='本机安装 · 只读'
    environment='Euclid-normal'
    version='5b02525-readonly-3'
    previous_version='5b02525-readonly-2'
    predecessors=(previous_version,'5b02525-readonly-1')
    timeout=45
    domain='欧几里得普通模式，X/Z −2048…2047，Y −128…127，抽卡 1…767，指定门码另查已解锁的紫色星系'
    unsupported={'hull.black'}

    def __init__(self,root,executable=None,*,role=None):
        self.role=role or ('model' if type(self) is LocalModel else 'direct')
        self.root=Path(root)
        self.executable=executable or self.root/'env/Scripts/python.exe'
        self.portal_check=executable is None and type(self) is Private
        self.encounter_check=self.portal_check
        if executable is not None:
            self.version='5b02525-readonly-1'
        self.process=None
        self.guard=Lock()
        self.bus=Lock()
        self.serial=0
        self.closed=False
        self.io=ThreadPoolExecutor(max_workers=1)

    def cancel(self):
        with self.guard:
            self.serial+=1
            self._stop()

    def _stop(self):
        p=self.process
        self.process=None
        if p:
            worker_tree.stop(p)

    def close(self):
        self.closed=True
        self.cancel()
        self.io.shutdown(wait=True,cancel_futures=True)

    def request(self,op,**payload):
        epoch=self.serial
        with self.bus:
            with self.guard:
                if self.closed or epoch!=self.serial:
                    raise InterruptedError('查询已取消')
                if not self.process:
                    entry=['worker.py']
                    if self.portal_check or type(self) is LocalModel:
                        entry=['-c',"import runpy,sys;runpy.run_path(sys.argv[1],run_name='__main__')",
                               str(Path(__file__).resolve().with_name('region.py')),self.role]
                    self.process=worker_tree.start(
                        [self.executable,'-E','-s','-B','-u','-X','utf8',*entry],self.root)
                p=self.process
            try:
                p.stdin.write(json.dumps(dict(op=op,**payload),allow_nan=False).encode()+b'\n')
                p.stdin.flush()
                line=self.io.submit(p.stdout.readline,64*1024*1024).result(timeout=self.timeout)
                if not line.endswith(b'\n'):
                    raise RuntimeError('来源意外中断或响应超限')
                data=json.loads(line)
                if data.get('error'):
                    raise RuntimeError('本机读取失败 · '+data['error'])
                if epoch!=self.serial:
                    raise InterruptedError
                return data
            except Exception as exc:
                with self.guard:
                    if epoch!=self.serial:
                        raise InterruptedError('查询已取消') from None
                    self._stop()
                raise

    def _query(self,op,key):
        row=self.request(op,key=key)
        row['address']=tuple(row['address'])
        if self.portal_check:
            check_proof(key,row)
        return row

    def base(self,key):
        return self._query('base',key)

    def confirm(self,key):
        return self._query('confirm',key)


def source_digest(files):
    """A checkout with Windows line endings has the same source identity."""
    from hashlib import sha256
    digest=sha256()
    for name,path in sorted(files.items()):
        digest.update(name.encode())
        digest.update(sha256(path.read_bytes().replace(b'\r\n',b'\n')).digest())
    return digest.hexdigest()


def helper_digest(root):
    from hashlib import sha256
    if root.resolve(strict=True)!=root.absolute():
        raise ValueError('引擎安装目录不符')
    exe=root/'env/Scripts/python.exe'
    stamp=root/'launcher.sha256'
    files={}
    for folder in (root,root/'shapes',root/'systems'):
        for path in folder.glob('*.py'):
            files[path.relative_to(root).as_posix()]=path
    for path in [exe,stamp,*files.values()]:
        if path.resolve(strict=True)!=path.absolute() or not path.is_file():
            raise ValueError('引擎文件路径不符')
    if sha256(exe.read_bytes()).hexdigest()!=stamp.read_text(encoding='ascii').strip():
        raise ValueError('引擎解释器已改变')
    return source_digest(files)


PACKAGE_ID='e3b0da68a3a275657449a4599f22bc12c3398ac930a90ed01a9e481b63d39fad'


def _tone(rgb):
    """An approximate label for the swatch, never evidence for matching."""
    hue,saturation,value=rgb_to_hsv(*(v/255 for v in rgb))
    if saturation<.08:
        return '雪白' if value>.93 else '银白' if value>.8 else '深灰' if value<.48 else '灰色'
    hue*=360
    family=next(name for end,name in (
        (9,'红'),(21,'橘红'),(38,'橙'),(49,'金黄'),(67,'黄'),(93,'黄绿'),
        (146,'绿'),(171,'青绿'),(194,'青'),(210,'天蓝'),(247,'蓝'),
        (282,'紫'),(318,'紫红'),(347,'玫红'),(361,'红')) if hue<end)
    if saturation<.27:
        return ('浅' if value>.8 else '灰')+family
    return ('深' if value<.6 else '浅' if saturation<.51 else '')+family+'色'


_PART_NAMES={
    '_WINGS_V':'上下分体翼','_WINGS_H':'水平翼','_WINGS_B':'支架翼',
    '_WINGSO_OFLIP':'折叠上翼','_WINGSO_OTOP':'开放式上翼','_WINGSO_CTOP':'闭合式上翼',
    '_WINGSU_LEGS':'坦克腿','_WINGSU_NULL':'细腿（无下翼）',
    '_WINGSU_OBOT':'开放式下翼','_WINGSU_CBOT':'闭合式下翼',
    '_WINGS1_NULL':'无水平翼','_WINGS1_O':'开放式水平翼','_WINGS1_C':'闭合式水平翼',
    '_WINGS1_BF':'下翼支架','_WINGS1_TF':'上翼支架',
    '_WINGS1B_CLOSEDTOP':'闭合式上翼','_WINGS1C_OPENTOP':'开放式上翼',
    '_WINGS1H_CLOSEDBOT':'闭合式下翼','_WINGS1H_OPENBOT':'开放式下翼',
    '_WINGS1_OBOT':'开放式下翼','_WINGS1_CBOT':'闭合式下翼',
    '_WINGS1H_OTOP':'开放式上翼','_WINGS1H_CTOP':'闭合式上翼',
    '_VAR_1':'折叠翼组件','_VAR_AA':'折叠翼组件','_NWTOP_FLIP':'折叠上翼',
    '_FRONTTIPS_NULL':'上下支架连接件','_TIPLIGHTS4_A':'配套翼尖灯',
    '_ASIDES_A2':'基础侧舷','_ASIDES_A5':'基础侧舷',
    '_AFRONT_SNOUT1':'基础机鼻','_AFRONT_SNOUT2':'加长机鼻',
    '_SKIRT_A':'重装侧裙','_SKIRT_B':'轻装侧裙','_LIGHTS_H':'独眼灯',
    '_GRILL_SNOUT22':'前颚格栅','_TEETH_A':'双牙','_TOPFLAP_A':'顶部立翼',
    '_AENDWINGS_ANT':'翼端天线','_ENGINE_A':'背部引擎',
    '_EXTRAWINGS_TOPS4Q':'加长翼段','_EXTRAWINGS_TOPS4ZZ':'加长翼段',
    '_VAR_A7':'七型装甲','_VAR_A8':'八型装甲','_BODYA_NULL':'无背部附加件',
    '_BODYA_1N':'背部附加件','_EXWINGS_5S436':'带灯延展翼','_EXWINGS_5S1':'带灯延展翼',
    '_EXWINGS_422F':'带灯延展翼','_EXWINGS_5S432':'标准延展翼','_EXWINGS_444':'标准延展翼',
    '_EXWINGSB_5STS3':'外接扩展翼',
}


def _part_name(row,option,index):
    oid=option['optionId']
    tag=oid.removeprefix(row['id'])
    # The helper reports an empty scene *locator*. A named baseline variant
    # may reuse its parent's geometry. Even NULL can lead to child components.
    option['locator']=bool(option.get('empty'))
    option['empty']=option['locator'] and tag.startswith('NULL') and not option.get('linked')
    if oid in _PART_NAMES:
        return _PART_NAMES[oid]
    if row['id']=='_LIGHTS_':
        return '无附加灯带' if option['empty'] else f'{tag} 型灯带'
    if option['empty']:
        return '无'+row['name']
    if option['locator']:
        return '基础款'
    if row['id'] in ('_ANTS_','_ANTSB_'):
        return '加装天线'
    if row['id'] in ('_TYPE_','_TYPEA_'):
        for code,name in (('BLACK','黑色翼鳍'),('WHITE','白色翼鳍'),('SENTINEL','哨兵翼鳍')):
            if tag.startswith(code):
                return name
    if tag in ('FULL','HALF','FULLBOT','HALFBOT','CARRIAGE'):
        return ('整幅' if tag.startswith('FULL') else '半幅' if tag.startswith('HALF') else '支架式')+row['name']
    if len(row['options'])==1:
        return '配套'+row['name']
    if len(tag)<=2 and tag.isalnum():
        return f'{tag} 型{row["name"]}'
    return f'{row["name"]}款式 {index}'


def _swatch_names(row):
    labels=[]
    for i,option in enumerate(row['options'],1):
        if option.get('rgb'):
            labels.append(_tone(option['rgb'][:3]))
        else:
            labels.append(option.get('name') or f'{row["name"]} {i}')
    counts=Counter(labels)
    for option,label in zip(row['options'],labels):
        option['name']=label if counts[label]==1 else f'{label} · {option["index"]:02d}'


_V_TIP='_WINGS_/_WINGS_V/_WINGSO_/_WINGSO_OFLIP/_VAR_/_VAR_1/_EXTRAWINGS_'
_B_TIP='_WINGS_/_WINGS_B/_CARRIAGE_/_CARRIAGE_B/_NWTOP_/_NWTOP_FLIP/_VAR_/_VAR_AA/_EXTRAWINGS_'


def _tip_light(packet,path,material):
    """Two small quads, one on each wing. Never substitute a hull or fin."""
    batches=[b for b in packet['batches'] if b['path']==path]
    if len(batches)!=1:
        return None
    lamp=batches[0]
    if lamp['glow'] is not True or lamp['material']!=material or lamp['channels']:
        return None
    try:
        xyz,idx,rgb=(b64decode(lamp[k],validate=True) for k in ('positions','indices','colors'))
    except (TypeError,ValueError):
        return None
    if (len(xyz)!=96 or len(idx)!=48 or len(rgb)!=24 or
            set(unpack('<12I',idx))!=set(range(8)) or not all(map(isfinite,unpack('<24f',xyz)))):
        return None
    return lamp


class LocalModel(Private):
    def prepare(self):
        if __package__.startswith('src.'):
            from ..core.catalogue import expand
        else:
            from core.catalogue import expand
        self.build=BUILD
        self.rows=expand(self.request('catalogue'))
        names=dict(zip(('PIT LIGHTS TOPFLAP WINGS WINGSO VAR EXTRAWINGS TYPE AXWINGSS JETTOP EXWINGS TIPLIGHTS4 TOPJETS '
            'WINGSU JETBOTS JETBOT WINGS1 SWINGS TIPLIGHT HORTOPW ENGINES JETS EXWINGSB WINGS1B WINGS1C WINGS1H '
            'HORBOTW CARRIAGE FRONTTIPS TRUNKTOP TYPEA ANTSB ANTS TRUNKBOT NWBOT EXTENSIONSBOT NWTOP EXTENSIONSTOP '
            'SKIRT SIDEENGINES UNDERWING ASIDES AFRONT GRILL TEETH AALTSKIRT AENDWINGS ENGINEFLAME ASKIRTING '
            'SKIRTWINGS ALTSKIRTING ENGINE BODYA').split(),
            ('驾驶舱 灯带与眼型 顶部小翼 机翼结构 上翼 翼型 加长翼 翼鳍 辅助翼 上喷口 延展翼 翼尖灯 顶部喷口 '
             '下翼与腿 下喷口组 下喷口 水平翼 侧翼 翼尖灯 水平上翼 引擎 喷口 扩展翼 副翼B 副翼C 水平副翼 '
             '水平下翼 起落架 前端 上支架 翼鳍样式 天线组 天线 下支架 下部机翼 下延长件 上部机翼 上延长件 '
             '裙甲 侧引擎 下挂翼 侧舷 机鼻 格栅 前颚 侧装甲 翼端 喷口组件 裙边 裙翼 附加裙甲 背脊 背部').split(),strict=True))
        roles={('VAR','_AALTSKIRT_A'):'侧装甲款式',
               ('CARRIAGE','_NWTOP_CARRIAGE'):'上翼架',
               ('CARRIAGE','_NWBOT_CARRIAGE'):'下翼架'}
        for row in self.rows:
            if row['kind']=='part':
                key=row['id'].strip('_')
                # Repeated slot IDs can serve different purposes under a branch.
                parent=row['path'].rpartition('/')[0].rpartition('/')[2]
                row['name']=roles.get((key,parent),names.get(key,key))
                for i,o in enumerate(row['options'],1):
                    o['name']=_part_name(row,o,i)
            else:
                _swatch_names(row)

    @cached_property
    def _fold_light(self):
        # This build gives the B tip no skin matrices. Its V counterpart has
        # the same parked geometry and is driven by the same joints as both fins.
        row=next((r for r in self.rows if r['path']==_V_TIP),None)
        if not row or not any(o['optionId']=='_EXTRAWINGS_TOPS4Q' for o in row['options']):
            return None
        selected={**row['requires'],_V_TIP:'_EXTRAWINGS_TOPS4Q'}
        picks=[dict(path=p,optionId=v) for p,v in selected.items()]
        def reference(flying):
            packet=self.request('mesh',selections=picks,colours={},flying=flying)
            return _tip_light(packet,_V_TIP,'LIGHTS_MAT6.MATERIAL.MBIN')
        parked=reference(False)
        flown=reference(True)
        if (parked and flown and parked['indices']==flown['indices'] and
                parked['colors']==flown['colors'] and parked['positions']!=flown['positions']):
            return parked,flown['positions']
        return None

    def mesh(self,selections,colours,flying):
        packet=self.request('mesh',selections=selections,colours=colours,flying=flying)
        if (not flying or getattr(self,'build',None)!=BUILD or
                not any(s['path']==_B_TIP and s['optionId']=='_EXTRAWINGS_TOPS4ZZ' for s in selections)):
            return packet
        lamp=_tip_light(packet,_B_TIP,'LIGHTS_MAT6_DEFAULT.MATERIAL.MBIN')
        if lamp and self._fold_light:
            parked,positions=self._fold_light
            if all(lamp[k]==parked[k] for k in ('positions','indices','colors')):
                lamp['positions']=positions
        return packet


def installed_source(root):
    from .source import Source
    if not (root/'worker.py').is_file():
        offline=Source()
        offline.reason='未安装本机只读引擎，请按说明安装。当前使用离线工坊。'
        return offline
    game=find_game()
    if game is None:
        offline=Source()
        offline.reason='未找到游戏安装目录，可手动选择目录。当前使用离线工坊。'
        return offline
    try:
        verify_build(game)
    except (OSError,ValueError):
        offline=Source()
        offline.status='incompatible'
        offline.reason='未识别此游戏程序或资源包版本，已停用真实查询。'
        return offline
    engine=Private(root)
    model=LocalModel(root)
    try:
        if helper_digest(root)!=PACKAGE_ID:
            raise ValueError
        info=model.request('hello')
        if info!={'build':BUILD,'manifest':BANKS}:
            raise ValueError
        model.prepare()
        from .glyphs import load
        model.glyphs=load(root,model.executable)
        if len(model.rows)!=100 or sum(len(r['options']) for r in model.rows)!=407:
            raise ValueError
    except (OSError,ValueError,RuntimeError,KeyError,TypeError):
        engine.close()
        model.close()
        offline=Source()
        offline.status='unverified'
        offline.reason='本机只读引擎初始化失败，请核对安装版本与依赖。当前使用离线工坊。'
        return offline
    return Source(engine,BUILD,BUILD,True,model)

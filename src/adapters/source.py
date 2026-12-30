"""Bridge for reviewed, version-pinned providers supplied by the application only."""
from .region import address_index


class Source:
    def __init__(self,provider=None,resources=None,build=None,approved=False,model=None):
        self.model=model
        self.approved=approved is True
        self.provider=provider
        self.resources=resources
        self.build=build
        self.identity=None
        if provider is None:
            self.status='resources' if resources else 'offline'
            self.reason='缺少星系生成来源' if resources else '未接入获准的原生模型与星系生成来源'
        elif not self.approved:
            self.status='unverified'
            self.reason='来源或候选域尚未核验'
        elif not build or resources!=build:
            self.status='incompatible'
            self.reason='游戏资源与生成器构建不一致'
        else:
            missing=self._missing()
            if missing:
                self.status='unverified'
                self.reason='来源缺少'+'、'.join(missing)
                return
            self.identity=(provider.name,build,provider.version,provider.environment)
            if not all(isinstance(x,str) and x for x in self.identity):
                raise ValueError('构建标识不完整')
            self.status='ready'
            self.reason=''

    def _missing(self):
        p=self.provider
        needed={'base':'星系查询','confirm':'天体与外形复核','cancel':'取消能力'}
        missing=[label for name,label in needed.items() if not callable(getattr(p,name,None))]
        domain=getattr(p,'domain',None)
        if not isinstance(domain,str) or not domain.strip():
            missing.append('覆盖域说明')
        seconds=getattr(p,'timeout',None)
        if type(seconds) not in (int,float) or not 0<seconds<float('inf'):
            missing.append('超时限制')
        if not all(isinstance(getattr(p,k,None),str) and getattr(p,k).strip()
                   for k in ('name','version','environment')):
            missing.append('来源版本或环境')
        return missing

    def glyphs(self):
        model=self.model
        if not self.approved or not self.resources or self.resources!=getattr(model,'build',None):
            return {}
        images=getattr(model,'glyphs',None)
        if not isinstance(images,dict) or set(images)!=set('0123456789ABCDEF'):
            return {}
        if not all(isinstance(v,bytes) and len(v)<=262144 and v.startswith(b'\x89PNG\r\n\x1a\n')
                   for v in images.values()):
            return {}
        return images

    def info(self):
        p=self.provider
        catalogue=bool(self.approved and self.model and getattr(self.model,'rows',None)
                       and self.resources and self.model.build==self.resources)
        ready=catalogue and callable(getattr(self.model,'mesh',None))
        missing=self._missing() if self.status=='ready' else []
        status='unverified' if missing else self.status
        return dict(status=status,build=self.build,resources=self.resources,
                    approved=self.approved,base=callable(getattr(p,'base',None)),
                    confirm=callable(getattr(p,'confirm',None)),modelReady=ready,catalogueReady=catalogue,glyphsReady=bool(self.glyphs()),
                    buildMatch=bool(self.build and self.build==self.resources),
                    unsupported=sorted(getattr(p,'unsupported',())),domain=getattr(p,'domain',None),timeout=getattr(p,'timeout',None),
                    cancel=callable(getattr(p,'cancel',None)),version=getattr(p,'version',None),
                    name=getattr(self.provider,'name',None),reason='来源缺少'+'、'.join(missing) if missing else self.reason,
                    environment=getattr(self.provider,'environment',None))

    def mesh(self,selections,colours,flying):
        if not self.info()['modelReady']:
            raise ValueError('缺少当前构建的模型')
        result=self.model.mesh(selections,colours,flying)
        keys={'batches','centers','flightEmitters'}
        if not isinstance(result,dict) or set(result)!=keys or not all(isinstance(result[k],list) for k in keys):
            raise ValueError('模型数据不完整')
        ids=result['flightEmitters']
        if (len(ids)!=len(result['centers']) or len(ids)!=len(set(ids)) or len(ids)>512
                or not all(isinstance(x,str) and x and '/' not in x and chr(92) not in x for x in ids)
                or not all(isinstance(c,list) and len(c)==3 and all(type(a) in (int,float) and abs(a)<10000 for a in c)
                           for c in result['centers'])):
            raise ValueError('喷口数据不完整')
        allowed={x['path'] for x in selections}|{''}
        channels={x['path'] for x in self.model.rows if x['kind']=='colour'}
        import base64
        for b in result['batches']:
            if (set(b)!={'path','material','glow','positions','indices','colors','channels'}
                    or b['path'] not in allowed or any(c in b['material'] for c in ('/','\\',':'))
                    or not set(b['channels'])<=channels or type(b['glow']) is not bool):
                raise ValueError('不允许的网格字段')
            n=len(base64.b64decode(b['positions'],validate=True))
            indices=base64.b64decode(b['indices'],validate=True)
            if (not n or n%12 or len(indices)%12 or not indices or
                    max(memoryview(indices).cast('I'))>=n//12 or
                    len(base64.b64decode(b['colors'],validate=True))!=n//4):
                raise ValueError('无效的网格大小或索引')
        return result

    def require(self):
        info=self.info()
        if info['status']!='ready':
            raise ValueError(info['reason'])

    def _get(self,key,method):
        self.require()
        if len(key)!=4 or not all(type(i) is int for i in key):
            raise ValueError('地址格式错误')
        x,y,z,i=key
        if not (-2048<=x<2048 and -2048<=z<2048 and -128<=y<128 and address_index(i)):
            raise ValueError('地址超出候选域')
        if i>767 and not getattr(self.provider,'portal_check',False):
            raise ValueError('地址超出候选域')
        row=getattr(self.provider,method)(key)
        if not isinstance(row,dict) or row.get('build')!=self.build or row.get('address')!=key:
            raise ValueError('来源构建或地址不符')
        return row

    def base(self,key):
        row=self._get(key,'base')
        if type(row.get('valid')) is not bool:
            raise ValueError('星系有效性未知')
        if row['valid'] and type(row.get('inhabited')) is not bool:
            raise ValueError('居民状态未知')
        return row

    def confirm(self,key):
        return self._get(key,'confirm')

from dataclasses import dataclass, asdict
import time
import math

@dataclass
class Reception:
    payload: bytes
    source: str
    transport: str
    timestamp: float = 0
    rssi: int = None
    channel: int = None
    synthetic: bool = False
    def __post_init__(self):
        if not isinstance(self.payload,bytes) or len(self.payload)>228:
            raise ValueError('Invalid RID payload envelope')
        if not isinstance(self.source,str) or not 1<=len(self.source)<=64:
            raise ValueError('Invalid reception source')
        if self.transport not in ('wifi-beacon','wifi-nan','ble-legacy','ble-extended','ble-unknown-phy'):
            raise ValueError('Invalid reception transport')
        if not isinstance(self.synthetic,bool):raise ValueError('Invalid synthetic marker')
        if not isinstance(self.timestamp,(int,float)) or not math.isfinite(self.timestamp) or not 0<=self.timestamp<=32503680000:
            raise ValueError('Invalid reception timestamp')
        if self.rssi is not None and (not isinstance(self.rssi,int) or not -128<=self.rssi<=127):raise ValueError('Invalid RSSI')
        if self.channel is not None and (not isinstance(self.channel,int) or not 1<=self.channel<=233):raise ValueError('Invalid channel')
        if not self.timestamp:
            self.timestamp = time.time()
    def as_dict(self):
        d = asdict(self)
        d['payload'] = self.payload.hex()
        return d
    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        d['payload'] = bytes.fromhex(d['payload'])
        return cls(**d)

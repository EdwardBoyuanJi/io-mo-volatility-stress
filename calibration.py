"""Replay historical joint moves on a user-supplied opening book. Offline and local only."""
from pathlib import Path
from datetime import date
from collections import Counter
import argparse
import math
import model, research


def observed_history(chain,levels,day,calendar):
    if day not in calendar or day not in chain:
        raise ValueError('valuation day unavailable')
    valid={}
    days=[d for d in calendar if d<=day]
    for d in days:
        if d not in chain:continue
        try:valid[d]=model.fit(chain[d])
        except ValueError:continue
        for i,root in enumerate(('IO','MO')):
            if abs(model.spot(chain[d],root)-levels[d][i])>.01:raise ValueError(('spot mismatch',d))
    observations=[]
    history=[]
    for d,e in zip(days,days[1:]):
        changes=[b/a-1 for a,b in zip(levels[d],levels[e],strict=True)]
        observations.append((d,e,changes))
        if d in valid and e in valid:
            delta={u:[b-a for a,b in zip(valid[d][u],valid[e][u],strict=True)] for u in ('IO','MO')}
            history.append((model.shock(*changes),delta))
    if day not in valid or len(history)<60:
        raise ValueError(('require current dual fit and 60 complete adjacent pairs',day,len(history)))
    return valid[day],model.train(history),history,observations

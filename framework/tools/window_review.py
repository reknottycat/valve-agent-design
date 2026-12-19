"""Check the sufficiency of a short stable interval, not product quality."""
import csv
from io import StringIO
import re
from statistics import fmean
import research_sources as sources
from research_trace import require


def applicable(order, supplied):
    topic = re.search(r"稳定|稳态|波动|收敛|漂移|平稳|趋稳|漂移|振荡|判稳|稳定性|是否达标|"
                      r"convergen|stabili[tz]|steady[ -]state|plateau|settling|drift", order, re.I)
    edit = re.search(r"翻译|排版|排序|错别字|译成|拼写|补标点|translation|typo",order,re.I)
    if edit and not re.search(r"判断|评估|复核|验证|分析|compare|assess|check", order,re.I):
        return False
    return bool(topic and any(set(raw.split(b"\n",1)[0].strip().split(b"\t"))
                & {b"step", b"iteration", b"sample_no"} for _,raw in supplied))


def compare(supplied):
    """Summarise the last fifth against all values and five disjoint block means.

    Group and order validation is shared with the ordinary numeric reviewer.
    The first to last block displacement and the ranges have the source unit.
    No numerical thresholds, implied time, trend test, or automatic verdict.
    """
    output=[]
    for _,data in supplied:
        profile=sources.observations(data)
        if not profile:
            continue
        summary=list(csv.DictReader(profile, delimiter="\t"))
        groups={}
        for row in csv.DictReader(StringIO(data.decode("utf8")),delimiter="\t",strict=True):
            group=sources.group_key(row)
            groups.setdefault(group,[]).append(row)
        for item in summary:
            column=item["metric"]
            x=[float(row[column]) for row in groups[item["series"]]]
            n=len(x)
            require(n==int(item["n"]) and n>=10,"WINDOW_GROUP_DRIFT")
            k=n//5
            # Give any middle remainder to the central block. End windows stay equal.
            cuts=(0,k,2*k,n-2*k,n-k,n)
            means=[fmean(x[a:b]) for a,b in zip(cuts,cuts[1:])]
            width=max(x)-min(x)
            short=max(x[-k:])-min(x[-k:])
            if width==0:
                state="CONSTANT_TRACE"
            elif short==0:
                state="FLAT_TAIL_WITH_CHANGE"
            elif short<width:
                state="NARROWER_TAIL"
            else:
                state="SAME_SPAN"
            output.append((sources.sha(data),item["series"],column,n,k,width,short,*means,
                           state,"NO_TRANSFER"))
    return output


FIELDS="input_sha256 group metric n tail_n full_range tail_range block1 block2 block3 block4 block5 pattern transfer".split()

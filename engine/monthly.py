"""General monthly image counts without environmental models."""
from datetime import date
from engine.query import validate

def windows(start,end):
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if a>b or (b-a).days>396: raise ValueError("Select at most 397 inclusive days")
    from datetime import timedelta
    exclusive=b+timedelta(days=1)
    while a<exclusive:
        next_month=date(a.year+(a.month==12),a.month%12+1,1)
        e=min(next_month,exclusive)
        yield a.strftime("%Y-%m"),a.isoformat(),e.isoformat()
        a=e

def counts(ee,dataset,bounds,start,end):
    periods=list(windows(start,end))
    validate(dataset,bounds,start,start)
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    col=ee.ImageCollection(dataset).filterBounds(region)
    result=ee.Dictionary({m:col.filterDate(a,b).size() for m,a,b in periods}).getInfo()
    return [{"month":m,"start":a,"end_exclusive":b,"scenes":result[m]} for m,a,b in periods]

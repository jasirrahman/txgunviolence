import pandas as pd, json, re, math, os
# Folder holding the raw files below; override with TXGV_UPLOADS=/path/to/folder/
U=os.environ.get('TXGV_UPLOADS','/mnt/user-data/uploads/')
RAW=U+'e214e29b-Gun_Violence_Archive_-_Texas_Gun_Sense_-_Jasir_Rahman_-_Incidents_and_Participants_-_20140101-20251231.xlsx'

inc=pd.read_excel(RAW, sheet_name='Incidents 20140101-20251231', header=6)
inc.columns=[c.strip() for c in inc.columns]
inc['Date']=pd.to_datetime(inc['Date'], errors='coerce')
inc['year']=inc['Date'].dt.year
print('raw rows', len(inc), 'years', inc.year.min(), '-', inc.year.max())

# ---- category rules from Incident Characteristics ----
def cats(s):
    lines=[l.strip().lower() for l in str(s).split(chr(10))] if isinstance(s,str) else []
    L=set(lines)
    out=set()
    def any_start(*pre): return any(l.startswith(p) for l in lines for p in pre)
    if any_start('suicide^','murder/suicide','attempted murder/suicide'): out.add('suicide')
    if 'domestic violence' in L: out.add('dv')
    if any_start('mass shooting','mass murder'): out.add('mass')
    if any_start('assault weapon'): out.add('aw')
    if any_start('accidental shooting','accidental/negligent discharge','playing with gun','child injured','child killed','child picked up'): out.add('accidental')
    if any_start('officer involved'): out.add('police')
    shot = any_start('shot - dead','shot - wounded','shots fired','non-shooting')
    if shot and not (out & {'suicide','accidental','police'}): out.add('homicide')
    return out

inc['_cats']=inc['Incident Characteristics'].apply(cats)
for k in ['suicide','dv','mass','aw','accidental','police','homicide']:
    inc[k]=inc['_cats'].apply(lambda s,k=k: k in s)

d25=inc[inc.year==2025].copy()
print('2025 rows', len(d25))

# ---- district aggregates recomputed from raw (all years + 2025) ----
def agg(df, col):
    g=df.groupby(col).agg(inc=('Incident ID','count'),
                          killed=('# Victims Killed','sum'),
                          injured=('# Victims Injured','sum')).reset_index()
    g=g.rename(columns={col:'district'})
    g['district']=g['district'].astype(int)
    for k in ['suicide','dv','mass','aw','accidental','police','homicide']:
        c=df[df[k]].groupby(col).size()
        g[k]=g['district'].map(c).fillna(0).astype(int)
    return g

H25=agg(d25,'State House District'); S25=agg(d25,'State Senate District')
HALL=agg(inc.dropna(subset=['State House District']),'State House District')
SALL=agg(inc.dropna(subset=['State Senate District']),'State Senate District')

# ---- population ----
hp=pd.read_csv(U+'d52ca8b0-House_District_Demographics.csv').dropna(subset=['district'])
sp=pd.read_csv(U+'3e41284c-Senate_District_Demographics.csv').dropna(subset=['district'])
hpop=dict(zip(hp.district.astype(int), hp.Total.astype(int)))
spop=dict(zip(sp.district.astype(int), sp.total_pop.astype(int)))

def attach(g, pop):
    g['pop']=g['district'].map(pop)
    g['rate']=(g['inc']/g['pop']*100000).round(2)
    return g
for g,p in [(H25,hpop),(HALL,hpop),(S25,spop),(SALL,spop)]: attach(g,p)

# ---- most severe incidents per district (2025, by victims) ----
# Each district gets the union of its overall top 3 and the top 3 within every
# category, in one severity-sorted list. Each record carries `cat`, the same
# 7-char flag string as pts[6]. The front end takes the first 3 for "all", or
# filters by a category flag and takes the first 3 for that category.
CATKEYS=['homicide','suicide','dv','mass','aw','accidental','police']
def top3(df, col):
    df=df.copy()
    df['_sev']=df['# Victims Killed'].fillna(0)*2+df['# Victims Injured'].fillna(0)
    out={}
    for dist, grp in df.groupby(col):
        srt=grp.sort_values('_sev', ascending=False)
        keep=set(srt.index[:3])
        for k in CATKEYS:
            keep.update(srt.index[srt[k].values][:3])
        rows=srt[srt.index.isin(keep)]
        out[int(dist)]=[{
            'date': r['Date'].strftime('%Y-%m-%d') if pd.notna(r['Date']) else '',
            'city': r['City'] if pd.notna(r['City']) else '',
            'addr': r['Address'] if pd.notna(r['Address']) else '',
            'k': int(r['# Victims Killed'] or 0), 'i': int(r['# Victims Injured'] or 0),
            'src': [u for u in str(r['Sources']).split('\n') if u.startswith('http')][:3],
            'cat': ''.join('1' if r[k] else '0' for k in CATKEYS),
        } for _,r in rows.iterrows()]
    return out

# ---- incident points (2025) ----
pts=[]
for _,r in d25.dropna(subset=['Latitude','Longitude']).iterrows():
    c=r['_cats']
    pts.append([round(float(r['Latitude']),4), round(float(r['Longitude']),4),
                int(r['State House District']) if pd.notna(r['State House District']) else 0,
                int(r['State Senate District']) if pd.notna(r['State Senate District']) else 0,
                int(r['# Victims Killed'] or 0), int(r['# Victims Injured'] or 0),
                ''.join(['1' if k in c else '0' for k in ['homicide','suicide','dv','mass','aw','accidental','police']]),
                r['Date'].strftime('%m/%d') if pd.notna(r['Date']) else '',
                (r['City'] if pd.notna(r['City']) else '')])

data={
 'meta':{'year':2025,'n':len(d25),'nPts':len(pts),
         'allYears':[int(inc.year.min()),int(inc.year.max())],'nAll':int(len(inc)),
         'catKeys':['homicide','suicide','dv','mass','aw','accidental','police']},
 'pts':pts,
 'house':{'y2025':H25.to_dict('records'),'all':HALL.to_dict('records'),'top':top3(d25,'State House District')},
 'senate':{'y2025':S25.to_dict('records'),'all':SALL.to_dict('records'),'top':top3(d25,'State Senate District')},
}
json.dump(data, open('data.json','w'), separators=(',',':'))
print('wrote data.json')
print('2025 statewide: inc',len(d25),'killed',int(d25['# Victims Killed'].sum()),'injured',int(d25['# Victims Injured'].sum()))
for k in data['meta']['catKeys']: print('  ',k, int(d25[k].sum()))
print('ALL-YEARS recomputed totals: house',int(HALL.inc.sum()),'senate',int(SALL.inc.sum()))

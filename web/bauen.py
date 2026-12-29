# Online-Ansicht mit simulierten Amps und Downloadseite bauen, nach web/neu. Vorher pakete/packen.sh laufen lassen (Pruefsummen).
import json,os,re,zipfile
os.chdir(os.path.dirname(os.path.abspath(__file__)));Z='../programm/';os.makedirs('neu',exist_ok=True);V=re.search(r'VERSION = "([\d.]+)"',open(Z+'ampsteuerung.py').read())[1]
n=json.load(open('neu.json',encoding='utf-8'));js=open('demo.js',encoding='utf-8').read().replace('__NEU__',json.dumps({k:x['preset'] for k,x in n.items()},ensure_ascii=False)).replace('__V__',V)
i=open(Z+'index.html',encoding='utf-8').read();s=open(Z+'setup.html',encoding='utf-8').read();alt=open('feedback.html',encoding='utf-8').read()
def e(t,a,b):
    assert t.count(a)==1,(t.count(a),a[:80]);return t.replace(a,b)
fd=re.search(r'<dialog id="fd".*?</dialog>',alt,re.S)[0].replace('0.18',V)
import hashlib as _h;W=V+'-'+_h.sha256((js+s+i).encode()).hexdigest()[:6]   # neue Demo auch bei gleicher Version: Browser soll neu laden
kopf='<meta name="robots" content="noindex,nofollow"><script src="demo.js?v=%s"></script>'%W
i=e(i,'<title>Ampsteuerung</title>','<title>Ampsteuerung Entwurf</title>'+kopf);s=s.replace('<head>','<head>'+kopf,1) if '<head>' in s else e(s,'<meta charset="utf-8">','<meta charset="utf-8">'+kopf)
i=e(i,"f.src='/setup'","f.src='setup.html?v=%s'"%W);i=e(i,'<div id="ver"></div></nav>','<a id="dl" href="download.html">Laden</a><button id="fb">Feedback</button><div id="ver"></div></nav>')
i=e(i,'</main>','<p class="s" style="margin:24px 0 8px"><a style="color:var(--ac)" href="/tools/">Alle Werkzeuge</a> · <a style="color:var(--ac)" href="/?page=impressum">Impressum und Datenschutz</a></p></main>')
i=e(i,'<div class="pan" id="bibp">','<div class="pan" id="bibp" hidden>')
i=e(i,"'Version '+S.version","S.version+' mit Beispieldaten. Es ist kein echter Amp verbunden.'")
i=e(i,'<section id="v-uebersicht">','<section id="v-uebersicht"><div class="hinw s">Entwurf %s mit Beispieldaten: Es ist kein echter Amp verbunden, alles darf verstellt werden. Monitor 3+4 fehlt absichtlich. <a href="download.html" style="color:var(--ac)">Programm für den echten Einsatz herunterladen</a></div>'%V)
i=e(i,'</style>','#ver{margin-top:0}#fb{margin-top:auto}#ff{display:grid;gap:12px}#ff .f{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}#ff label{display:grid;gap:4px;font-size:14px}#ff textarea{font:inherit;color:inherit;background:var(--p2);border:1px solid var(--ln);border-radius:6px;padding:10px;min-height:110px;width:100%}#fl p{overflow-wrap:anywhere;white-space:pre-wrap}@media(max-width:820px){#nav #dl{display:none}#fb{margin:0;padding:0 6px;font-size:14px;background:none;border:0;color:var(--dim)}}</style>')
i=e(i,'<dialog id="dlg"></dialog>','<dialog id="dlg"></dialog>'+fd)
i=e(i,'nav();zugang();runde();\n','''nav();zugang();runde();
$('#setup').hidden||0;const FK='amp-feedback-1';let fb={n:'',d:'',l:[]};try{const x=JSON.parse(localStorage.getItem(FK));if(x&&Array.isArray(x.l)){fb=x;fb.l=x.l.filter(y=>y.e==='%s')}}catch{}
const fsave=()=>merke(FK,JSON.stringify(fb)),fview=()=>{const v=wo().split('/')[0];return v==='amp'?'Einzelner Amp':v==='uebersicht'?'Übersicht':v[0].toUpperCase()+v.slice(1)},fdraw=()=>$('#fl').replaceChildren(...(fb.l.length?[E('h2','','Schon geschickt'),...fb.l.flatMap(x=>[E('div','s',x.a+', '+x.w+', '+x.v),E('p','',x.t)])]:[]));
$('#fb').onclick=()=>{$('#fn').value=fb.n;$('#ft').value=fb.d;$('#fv').textContent=fview();$('#fm').textContent='';fdraw();$('#fd').showModal();$('#ft').focus()};$('#fx').onclick=()=>$('#fd').close();$('#fn').oninput=e=>{fb.n=e.target.value.trim();fsave()};$('#ft').oninput=e=>{fb.d=e.target.value;fsave()};
$('#ff').onsubmit=async e=>{e.preventDefault();const t=$('#ft').value.trim(),b=$('#fgo'),m=$('#fm');if(!t)return $('#ft').focus();const x={n:fb.n,a:$('#fa').value,w:$('#fw').value,t,v:fview(),e:'%s',website:$('#fz').value};b.disabled=true;m.textContent='Wird geschickt';
 try{const r=await fetch('feedback.php',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(x)});if(!r.ok||(await r.text()).trim()!=='ok')throw 0;fb.l.unshift({a:x.a,w:x.w,t,v:x.v,e:x.e});fb.d=$('#ft').value='';fsave();fdraw();m.textContent='Danke, ist angekommen.'}catch{m.textContent='Hat nicht geklappt. Dein Text bleibt stehen, versuch es gleich noch mal.'}b.disabled=false};
'''%(V,V))
i=e(i,"$('#ende').onclick=","$('#ende').onclick=()=>meld('Hier auf der Webseite gibt es nichts zu beenden.',true);const _e=")
import hashlib,os
DL=os.environ.get('AUS','../ausgabe').rstrip('/')+'/';DN=sorted(os.listdir(DL));mb=lambda n:str(round(os.path.getsize(DL+n)/1e6))
dl=open('download.html',encoding='utf-8').read().replace('__V__',V).replace('__WIN__',mb('Ampsteuerung_Windows.exe')).replace('__AND__',mb('Ampsteuerung_Android.apk')).replace('__SUM__','<br>'.join(n+': '+hashlib.sha256(open(DL+n,'rb').read()).hexdigest() for n in DN))
open('neu/download.html','w',encoding='utf-8').write(dl)
for f,t in(('index.html',i),('setup.html',s),('demo.js',js)):open('neu/'+f,'w',encoding='utf-8').write(t)
print(V)

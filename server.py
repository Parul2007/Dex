import json,os,sys,time,urllib.request,urllib.error
src,out=sys.argv[1:3]; todo=json.load(urllib.request.urlopen(src)); done=json.load(open(out)) if os.path.exists(out) else {}
url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"; key=os.environ["GEMINI_API_KEY"]
import threading,queue
q=queue.Queue(); [q.put(x) for x in enumerate(todo.items()) if x[1][0] not in done]; lock=threading.Lock(); gate=[0.0]; pace=float(os.environ.get("PACE","4.2"))
def turn():
    with lock:
        w=max(0,gate[0]+pace-time.time()); gate[0]=time.time()+w
    time.sleep(w)
def work():
    while True:
        try: i,(k,b)=q.get_nowait()
        except queue.Empty: return
        for a in range(15):
            turn(); t=time.time()
            try:
                r=json.load(urllib.request.urlopen(urllib.request.Request(url,json.dumps(b).encode(),{"Content-Type":"application/json","Authorization":"Bearer "+key}),timeout=90))
                c=r["choices"][0]; m={x:y for x,y in c["message"].items() if x in("role","content","tool_calls")}; u=r.get("usage",{})
                with lock:
                    done[k]={"m":m,"f":c.get("finish_reason"),"u":{x:u.get(x,0) for x in("prompt_tokens","completion_tokens","total_tokens")},"t":round(time.time()-t,2)}; json.dump(done,open(out,"w"))
                break
            except urllib.error.HTTPError as e:
                msg=" ".join(e.read()[:1500].decode("utf8","ignore").split()); print(i,e.code,msg[:300] if a in(0,6) else "",flush=True)
                if "PerDay" in msg: print("DAILY LIMIT",flush=True); os._exit(1)
                if e.code not in(429,500,503): break
                time.sleep(25 if e.code==429 else 5)
            except Exception as e: print(i,type(e).__name__,flush=True); time.sleep(5)
T=[threading.Thread(target=work) for _ in range(6)]; [x.start() for x in T]; [x.join() for x in T]
print("DONE",len(done),"of",len(todo),flush=True)

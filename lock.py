"""Password-lock a page: gzip + AES-256-GCM (PBKDF2-SHA256), opened in the browser with WebCrypto.

Same scheme and loader as the other NMG team-password tools (Document Control, MSMS, PHMP, Mobilisation Compliance), so the one
team password opens them all. The page is written into the document once decrypted; the password is
kept in sessionStorage so the page's 15-minute 5-minute self-reload opens again without asking.
The plaintext never reaches the public site repo: only the loader + ciphertext do.
"""
import base64
import gzip
import json
import os
from html import escape

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ITERATIONS = 310_000


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def encrypt(inner_html: str, password: str) -> dict:
    if not password:
        raise ValueError("no password")
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(password.encode("utf-8"))
    # AESGCM appends the 16-byte tag to the ciphertext, the layout WebCrypto's decrypt expects.
    data = AESGCM(key).encrypt(iv, gzip.compress(inner_html.encode("utf-8"), compresslevel=9), None)
    return {"v": 1, "it": ITERATIONS, "s": _b64(salt), "i": _b64(iv), "d": _b64(data)}


def decrypt(payload: dict, password: str) -> str:
    """For tests: the browser's steps, in Python."""
    key = PBKDF2HMAC(algorithm=SHA256(), length=32, salt=base64.b64decode(payload["s"]),
                     iterations=payload["it"]).derive(password.encode("utf-8"))
    raw = AESGCM(key).decrypt(base64.b64decode(payload["i"]), base64.b64decode(payload["d"]), None)
    return gzip.decompress(raw).decode("utf-8")


def locked_page(inner_html: str, password: str, title: str, blurb: str, store_key: str) -> str:
    payload = json.dumps(encrypt(inner_html, password), separators=(",", ":"))
    return LOADER.replace("{{TITLE}}", escape(title)).replace("{{BLURB}}", escape(blurb)) \
        .replace("{{KEY}}", json.dumps(store_key)).replace("/*PAYLOAD*/null", payload)


LOADER = """<!DOCTYPE html>
<html lang="en-AU"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{{TITLE}}</title>
<link rel="icon" href="data:,">
<style>
:root{--bg:#ECEBE6;--tile:#fff;--fg:#22272B;--muted:#5E666C;--line:#DAD8CF;--navy:#083045;--on:#fff;--bad:#B23A32}
*{box-sizing:border-box}
body{margin:0;display:grid;justify-items:center;align-content:start;padding:48px 16px 16px;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
form{width:100%;max-width:380px;background:var(--tile);border:1px solid var(--line);border-top:4px solid var(--navy);border-radius:8px;padding:24px;display:grid;gap:12px}
h1{margin:0;font-size:20px}
p{margin:0;color:var(--muted);font-size:14px}
label{font-weight:600;font-size:14px}
input{width:100%;padding:10px 12px;font:inherit;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
button{padding:10px 14px;font:inherit;font-weight:600;border:0;border-radius:6px;background:var(--navy);color:var(--on);cursor:pointer}
button:disabled{opacity:.6;cursor:wait}
#msg{min-height:1.4em;color:var(--bad);font-size:14px}
</style></head><body>
<form id="f" autocomplete="off">
  <h1>{{TITLE}}</h1>
  <p>{{BLURB}}</p>
  <label for="pw">Team password</label>
  <input id="pw" type="password" required autofocus>
  <button id="go" type="submit">Open</button>
  <div id="msg" role="status" aria-live="polite"></div>
</form>
<script>
const P=/*PAYLOAD*/null, K={{KEY}};
const b64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
async function open(pw){
  const base=await crypto.subtle.importKey("raw",new TextEncoder().encode(pw),"PBKDF2",false,["deriveKey"]);
  const key=await crypto.subtle.deriveKey({name:"PBKDF2",salt:b64(P.s),iterations:P.it,hash:"SHA-256"},base,{name:"AES-GCM",length:256},false,["decrypt"]);
  const gz=await crypto.subtle.decrypt({name:"AES-GCM",iv:b64(P.i)},key,b64(P.d)); // throws on a wrong password
  const html=await new Response(new Blob([gz]).stream().pipeThrough(new DecompressionStream("gzip"))).text();
  try{sessionStorage.setItem(K,pw)}catch(e){}
  document.open();document.write(html);document.close();
}
const f=document.getElementById("f"),msg=document.getElementById("msg"),go=document.getElementById("go");
f.addEventListener("submit",async e=>{
  e.preventDefault();go.disabled=true;msg.textContent="";
  try{await open(document.getElementById("pw").value)}
  catch(err){go.disabled=false;msg.textContent=err&&err.name==="OperationError"?"That password is not right.":"This browser can't open the page. Try the latest Chrome or Edge."}
});
(async()=>{let pw=null;try{pw=sessionStorage.getItem(K)}catch(e){}
  if(pw){try{await open(pw)}catch(e){try{sessionStorage.removeItem(K)}catch(_){}}}})();
</script>
</body></html>
"""

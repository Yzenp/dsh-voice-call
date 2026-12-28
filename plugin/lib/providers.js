import {spawnSync} from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import {randomUUID} from 'node:crypto'

const fields=['deepseek','mimo','chat','speech']
export function describe(p) {
  const result={revision:p.revision||'',chat:p.chat||{},speech:p.speech||{}}
  for(const k of fields) result[k+'Saved']=!!p.keys?.[k]
  return result
}

function endpoint(value) {
  const u=new URL(value)
  const local=['localhost','127.0.0.1','[::1]'].includes(u.hostname)
  if(u.protocol!=='https:' && !(local && u.protocol==='http:')) throw Error()
  if(u.username||u.password||/[?#]/.test(value)||/\/(chat\/completions|audio\/speech)\/?$/.test(u.pathname)) throw Error()
  return u.href.replace(/\/+$/,'')
}

export function update(old,body) {
  if(body.revision!==(old.revision||'')) throw Error()
  const p={revision:randomUUID(),keys:{...old.keys}}
  for(const k of fields){
    if(body.clear?.[k]===true) delete p.keys[k]
    const key=body.keys?.[k]?.trim()
    if(key){
      if(!/^[!-~]{1,2048}$/.test(key)) throw Error()
      p.keys[k]=key
    }
  }
  for(const k of ['chat','speech']){
    const item=body[k]
    if(typeof item?.enabled!=='boolean') throw Error()
    if(!item.enabled){
      if(body.keys?.[k]?.trim())throw Error()
      p[k]={...old[k],enabled:false}
      continue
    }
    const base=endpoint(item.base.trim())
    if(old[k]?.base!==base && !body.keys?.[k]?.trim()) throw Error()
    if(!p.keys[k]) throw Error()
    const valid=x=>typeof x==='string'&&/^[\p{L}\d_./:@+-]{1,160}$/u.test(x)
    if(!valid(item.model)||k==='speech'&&!valid(item.voice)) throw Error()
    p[k]={enabled:true,base,model:item.model,...k==='speech'?{voice:item.voice}:{}}
  }
  return p
}

export function providerEnv(p){
  const env={VOICE_CHAT_BASE:'',VOICE_SPEECH_BASE:''}
  for(const k of ['chat','speech']) if(p[k]?.enabled){
    const prefix='VOICE_'+k.toUpperCase()+'_'
    Object.assign(env,{[prefix+'BASE']:p[k].base,[prefix+'MODEL']:p[k].model,[prefix+'KEY']:p.keys[k]})
    if(k==='speech') env.VOICE_SPEECH_VOICE=p[k].voice
    else Object.assign(env,{KNOWLEDGE_ENABLED:'0',ROUTE_GEAR:'off'})
    env.TALKER_ENABLED='0'
  }
  return env
}

// Windows DPAPI, current user. Only stdin carries the secret.
function protect(input,encrypt){
  const exe=path.join(process.env.ProgramFiles,'PowerShell','7','pwsh.exe')
  const script="$ErrorActionPreference='Stop'; $s=[Console]::In.ReadToEnd(); "+
    (encrypt?"[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Protect([Convert]::FromBase64String($s),$null,'CurrentUser'))":
             "[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($s),$null,'CurrentUser'))")
  const r=spawnSync(exe,['-NoLogo','-NoProfile','-NonInteractive','-Command',script],
    {input,encoding:'utf8',windowsHide:true,timeout:8000})
  if(r.status!==0||!r.stdout.trim())throw Error()
  return r.stdout.trim()
}
export function vault(dir){
  const file=path.join(dir,'providers.dpapi')
  let cache
  return {
    read(){
      if(!fs.existsSync(file))return {}
      return cache??=JSON.parse(Buffer.from(protect(fs.readFileSync(file,'ascii'),false),'base64').toString())
    },
    save(body){
      const p=update(this.read(),body)
      const encrypted=protect(Buffer.from(JSON.stringify(p)).toString('base64'),true)
      fs.mkdirSync(dir,{recursive:true})
      const tmp=file+'.'+randomUUID()
      fs.writeFileSync(tmp,encrypted,{flag:'wx',mode:0o600})
      fs.renameSync(tmp,file)
      cache=p
      return describe(p)
    }
  }
}

export function localRequest(req){
  try{
    const host=req.headers.host
    const origin=new URL('http://'+host)
    return ['localhost','127.0.0.1','[::1]'].includes(origin.hostname) &&
      req.headers['x-voice-settings']==='1' &&
      (!req.headers['sec-fetch-site']||req.headers['sec-fetch-site']==='same-origin') &&
      (req.method==='GET'||(req.method==='POST'&&req.headers.origin===origin.origin&&req.headers['content-type']==='application/json'))
  }catch{return false}
}

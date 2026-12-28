import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {vault,localRequest,describe,update,providerEnv} from '../plugin/lib/providers.js'
const body={revision:'',keys:{chat:'dummy-key-chat',speech:'dummy-key-tts'},chat:{enabled:true,base:'https://example.org/v1',model:'test/flash'},speech:{enabled:true,base:'http://localhost:8000/v1',model:'voice',voice:'amber'}}
const p=update({},body)
const env=providerEnv(p)
assert.equal(env.VOICE_CHAT_KEY,body.keys.chat)
assert.equal(env.VOICE_SPEECH_KEY,body.keys.speech)
assert.equal(env.KNOWLEDGE_ENABLED,'0')
assert(!JSON.stringify(describe(p)).includes('dummy-key'))
assert.throws(()=>update(p,body))
for(const base of ['https://other.example/v1','http://example.org','https://name:pwd@example.org']) {
  assert.throws(()=>update(p,{...body,revision:p.revision,keys:{},chat:{...body.chat,base}}))
}
const headers={host:'localhost:17860',origin:'http://localhost:17860','x-voice-settings':'1','content-type':'application/json'}
assert(localRequest({method:'POST',headers}))
assert(!localRequest({method:'POST',headers:{...headers,origin:'http://evil.example'}}))
if(process.platform==='win32'){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'voice-config-test-'))
  const saved=vault(dir).save(body)
  assert(!fs.readFileSync(path.join(dir,'providers.dpapi'),'ascii').includes('dummy-key'))
  const store=vault(dir)
  assert.deepEqual(describe(store.read()),saved)
  store.save({revision:saved.revision,chat:{enabled:false},speech:{enabled:false},clear:{chat:true,speech:true}})
  assert.deepEqual(store.read().keys,{})
  fs.unlinkSync(path.join(dir,'providers.dpapi'))
  fs.rmdirSync(dir)
}
console.log('PASS provider storage, key isolation, endpoint changes, clear and origin checks')

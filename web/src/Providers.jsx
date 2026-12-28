import React from 'react'
async function requestProfile(body) {
        const r=await fetch('/dsh-voice-card/providers',{
            method:body?'POST':'GET',cache:'no-store',
            headers:{'X-Voice-Settings':'1','Content-Type':'application/json'},
            body:body?JSON.stringify(body):undefined
        })
        const result=await r.json()
        if(!result.ok)throw Error(result.reason || '暂时无法访问设置')
        return result
    }

    function ProviderPanel({account,onSaved}){
        const h=React.createElement
        const p=account.profile
        const [draft,set]=React.useState(()=>({chat:p.chat,speech:p.speech,keys:{},clear:{},revision:p.revision}))
        const [note,notify]=React.useState('')
        const [busy,lock]=React.useState(false)
        const change=(k,field,value)=>{
            notify('')
            set(prev=>({...prev,[k]:{...prev[k],[field]:value}}))
        }
        function keyField(k,name){
            const saved=p[k+'Saved']
            const inherited=(k==='deepseek'&&account.dsReady)||(k==='mimo'&&account.mimoReady)
            const removed=draft.clear[k]
            const hint=removed?'保存后移除':saved?'已保存 · 留空保留':inherited?'沿用本地配置':'输入 API Key'
            return h('div',{className:'vl-field'},h('label',null,name,
              h('input',{type:'password',autoComplete:'new-password',spellCheck:false,disabled:removed,
                value:draft.keys[k]||'',placeholder:hint,onChange:e=>change('keys',k,e.target.value)})),
              saved&&h('button',{type:'button',onClick:()=>{change('keys',k,'');change('clear',k,!removed)}},removed?'撤销':'移除'))
        }
        function section(k,title,standard){
            const item=draft[k]
            const input=(field,label,hint)=>h('label',null,label,h('input',{value:item[field]||'',placeholder:hint,
              spellCheck:false,autoComplete:'off',onChange:e=>change(k,field,e.target.value)}))
            return h('section',null,
              h('label',null,title,h('select',{value:item.enabled?'custom':'default',onChange:e=>{change(k,'enabled',e.target.value==='custom');change('keys',k,'')}},
                h('option',{value:'default'},standard),h('option',{value:'custom'},'自定义 · OpenAI 兼容'))),
              item.enabled&&h('div',null,
                input('base','接口地址','https://example.com/v1'),input('model','模型名称','服务商提供的模型 ID'),
                k==='speech'&&input('voice','音色 ID','服务商提供的音色名称'),
                keyField(k,'API Key'),
                h('p',{className:'vl-note'},k==='chat'?'通话文字会发送至此服务。请使用支持流式对话的模型。自定义对话默认关闭本地知识库。':'回答文字会发送至此服务。需要支持 /audio/speech 和 24 kHz PCM 音频。')))
        }
        async function save(){
            for(const k of ['chat','speech']){
                const d=draft[k]
                if(!d.enabled)continue
                if(!d.base?.trim()||!d.model?.trim()||(k==='speech'&&!d.voice?.trim()))return notify('请补齐接口地址、模型和音色信息。')
                if(!draft.keys[k]?.trim()&&(!p[k+'Saved']||draft.clear[k]||p[k].base!==d.base.trim().replace(/\/+$/,'')))return notify('请为该接口填写密钥。更换地址时需要重新输入。')
            }
            const changes=['chat','speech'].map(k=>(k==='chat'?'对话文字 → ':'播报文字 → ')+(draft[k].enabled?draft[k].base+' · '+draft[k].model:k==='chat'?'DeepSeek':'本地配置的播报服务'))
            for(const [k,name] of Object.entries({deepseek:'DeepSeek',mimo:'MiMo',chat:'对话',speech:'播报'})){
                if(draft.clear[k])changes.push('移除 '+name+' 密钥')
                else if(draft.keys[k]?.trim())changes.push('保存 '+name+' 密钥')
            }
            if(draft.chat.enabled)changes.push('本次配置停用知识库。已开启的记忆可能发送给新模型。')
            if(!window.confirm(changes.join('\n')+'\n更新本机公开版的共用配置。下次通话生效，服务商可能计费。确认保存？'))return
            lock(true)
            try{
                const result=await requestProfile(draft)
                onSaved(result)
                set({chat:result.profile.chat,speech:result.profile.speech,revision:result.profile.revision,keys:{},clear:{}})
                notify('已保存，下次通话生效。')
            }catch(e){notify(e.message)}finally{lock(false)}
        }
        return h('fieldset',{className:'vl-services',disabled:busy},
          h('section',null,h('strong',null,'服务密钥'),keyField('deepseek','DeepSeek'),
            h('details',{},h('summary',null,'MiMo 音色'),keyField('mimo','MiMo')),
            h('p',{className:'vl-note'},'需要 Windows 和 PowerShell 7。密钥在本机加密保存，独立版各副本共用。移除后沿用原配置。')),
          section('chat','对话模型','DeepSeek'),
          section('speech','语音合成','沿用本地配置'),
          h('div',{className:'vl-actions'},h('span',{role:'status'},note||'各服务按所用账户计费。'),
            h('button',{type:'button',onClick:save},busy?'保存中…':'保存设置')))
    }



export default function Providers(){
 const [data,setData]=React.useState(null)
 React.useEffect(()=>{requestProfile().then(setData).catch(()=>setData(false))},[])
 return data?<ProviderPanel account={data} onSaved={setData}/>:<p>{data===false?'无法读取设置，请重启本机服务。':'正在加载…'}</p>
}

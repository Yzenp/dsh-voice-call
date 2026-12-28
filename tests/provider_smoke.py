"""Local-only protocol check, no cloud credentials or microphone."""
import os, asyncio, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bot'))
from aiohttp import web

async def main():
    seen=[]
    async def handle(req):
        data=await req.json()
        if req.path=='/v1/chat/completions':
            assert req.headers['Authorization']=='Bearer chat-test'
            assert data['model']=='demo/text' and 'thinking' not in data
            seen.append('chat')
            return web.Response(content_type='text/event-stream',text='data: {"id":"test","object":"chat.completion.chunk","model":"demo/text","created":1,"choices":[{"index":0,"delta":{"content":"hello"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
        assert req.headers['Authorization']=='Bearer speech-test'
        assert data['model']=='demo/tts' and data['voice']=='test' and data['response_format']=='pcm'
        seen.append('speech')
        return web.Response(body=bytes(4800),content_type='audio/pcm')
    app=web.Application()
    app.router.add_post('/v1/chat/completions',handle)
    app.router.add_post('/v1/audio/speech',handle)
    runner=web.AppRunner(app)
    await runner.setup()
    site=web.TCPSite(runner,'127.0.0.1',0)
    await site.start()
    url=f'http://127.0.0.1:{runner.addresses[0][1]}/v1'
    os.environ.update(VOICE_CHAT_KEY='chat-test',VOICE_CHAT_BASE=url,VOICE_CHAT_MODEL='demo/text',
                      VOICE_SPEECH_KEY='speech-test',VOICE_SPEECH_BASE=url,VOICE_SPEECH_MODEL='demo/tts',
                      VOICE_SPEECH_VOICE='test',DEEPSEEK_API_KEY='',MIMO_API_KEY='dummy',KNOWLEDGE_ENABLED='0')
    import services
    llm=services.build_llm()
    tts=services.build_tts()
    tts._sample_rate=tts._init_sample_rate  # direct test bypasses Pipecat pipeline setup
    try:
        stream=await llm._client.chat.completions.create(model=llm._settings.model,messages=[{'role':'user','content':'hi'}],stream=True)
        assert [c.choices[0].delta.content async for c in stream]==['hello']
        frames=[f async for f in tts.run_tts('测试','test')]
        assert sum(len(getattr(f,'audio',b'')) for f in frames)==4800, [type(f) for f in frames]
        assert seen==['chat','speech']
        print('PASS isolated custom chat + speech')
    finally:
        await llm._client.close()
        if tts._session: await tts._session.close()
        await runner.cleanup()

asyncio.run(main())

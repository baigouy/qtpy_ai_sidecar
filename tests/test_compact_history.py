import asyncio

from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.engine import Engine

def engine(tmp_path, **kw):
    e=Engine(Config(state_dir=str(tmp_path),**kw),backend=object(),hub_factory=lambda *a:None)
    return e

def add(e, ident, size, discovery):
    e.messages.append({'role':'tool','tool_call_id':ident,'content':'x'*size})
    e._tool_meta[ident]=(e._turn,discovery)

def test_nothing_is_shortened_while_the_context_has_room(tmp_path):
    e=engine(tmp_path,context_tokens=65536,compact_from=0.5)
    e._turn=1
    add(e,'old_edit',5000,False)
    e._turn=2
    assert e._outgoing()[-1]['content']=='x'*5000          # ~2k tokens of 64k: full results
    for i in range(30):add(e,f'find{i}',5000,True)          # ~52k tokens: past half the context
    assert len(e._outgoing()[1]['content'])<1000

def test_old_searches_and_earlier_turns_go_out_shortened_but_are_kept(tmp_path):
    e=engine(tmp_path,compact_from=0)
    e._turn=1
    add(e,'old_edit',5000,False)                 # an earlier turn's edit result
    e._turn=2
    for i in range(4):add(e,f'find{i}',5000,True)
    add(e,'edit',5000,False)                     # this turn's edit: never shortened
    sent={m.get('tool_call_id'):m['content'] for m in e._outgoing() if m.get('role')=='tool'}
    assert len(sent['old_edit'])<1000 and 'CURRENT_HOST_STATE' in sent['old_edit']
    assert len(sent['find0'])<1000 and len(sent['find1'])<1000
    assert len(sent['find2'])==len(sent['find3'])==5000      # the two latest searches stay whole
    assert len(sent['edit'])==5000
    assert all(len(m['content'])==5000 for m in e.messages if m.get('role')=='tool')   # history itself untouched

def test_by_default_nothing_the_model_read_is_shortened_while_there_is_room(tmp_path):
    """User 2026-12-16: "sure do change all these stupid rules" (earlier results were always
    cut to 400 characters). Earlier turns and older searches stay whole until room runs out."""
    assert Config().compact_from >= 0.9
    e=engine(tmp_path,context_tokens=65536)
    e._turn=1
    add(e,'old_edit',20000,False)
    e._turn=2
    for i in range(5):add(e,f'find{i}',20000,True)           # ~41k tokens of 64k
    assert [len(m['content']) for m in e._outgoing() if m.get('role')=='tool']==[20000]*6

def test_shortening_when_room_runs_out_is_said_once_in_the_chat(tmp_path):
    class Model:
        sent=[]
        async def complete(self,messages,tools,cancel,emit,**kw):
            self.sent.append(messages)
            return {'role':'assistant','content':'Done.'},{}
    class Hub:
        instructions=[]
        tools={}
        async def __aenter__(self):return self
        async def __aexit__(self,*a):pass
        def model_tools(self):return []
        def direct_ids(self):return {}
    seen=[]
    e=Engine(Config(state_dir=str(tmp_path),context_tokens=65536,provider='mistral',model='mistral-large-4',
                    base_url='https://api.mistral.ai/v1'),backend=Model(),hub_factory=lambda *a:Hub())
    e._turn=1
    add(e,'old',200000,False)                                  # ~67k tokens: over the context
    asyncio.run(e.turn('And now?',lambda kind,value:seen.append((kind,value))))
    assert [v for k,v in seen if k=='history_shortened']==[{'results':1}]
    assert any(Engine.SHORTENED in str(m.get('content')) for m in Model.sent[0])

def test_compact_history_can_be_switched_off(tmp_path):
    e=engine(tmp_path,compact_history=False)
    e._turn=1
    add(e,'old',5000,False)
    e._turn=2
    assert e._outgoing()[-1]['content']=='x'*5000

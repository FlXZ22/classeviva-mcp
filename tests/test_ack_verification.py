import pytest
from classeviva_mcp.client import CVError
from classeviva_mcp.acknowledgements import acknowledge


class Source:
    def __init__(self, change=False, error=False, present=True):
        self.changed=False; self.change=change; self.error=error; self.present=present; self.calls=[]
    def read(self,name,**kwargs):
        self.calls.append(name)
        if name=='notices':
            return {'items':[{'pubId':1,'evtCode':'CF','readStatus':self.changed}] if self.present else []}
        if name=='notes': return {'NTTE':[{'evtId':1,'readStatus':self.changed}]}
        if name.endswith('_ack'):
            if self.error: return {'error':'denied'}
            self.changed=self.change
            return {'ok':True}
        raise AssertionError(name)


def test_ack_success_requires_exact_target_readback():
    c=Source(change=False)
    result=acknowledge(c,'notice','CF',1,True)
    assert result['ok'] is False
    assert result['changed_remote_state'] is False
    assert result['outcome_uncertain'] is True


def test_ack_application_error_cannot_be_success_even_with_readback():
    result=acknowledge(Source(change=False,error=True),'notice','CF',1,True)
    assert result['ok'] is False
    assert not result['changed_remote_state']


def test_ack_verified_notice_and_note():
    for kind,code in [('notice','CF'),('note','NTTE')]:
        result=acknowledge(Source(change=True),kind,code,1,True)
        assert result['ok'] and result['changed_remote_state']
        assert result['verification']['readStatus'] is True


def test_ack_absent_target_rejected_without_post():
    c=Source(present=False)
    with pytest.raises(CVError): acknowledge(c,'notice','CF',1,True)
    assert not any(x.endswith('_ack') for x in c.calls)


def test_ack_false_confirmation_has_zero_network():
    c=Source()
    with pytest.raises(CVError): acknowledge(c,'notice','CF',1,False)
    assert c.calls==[]

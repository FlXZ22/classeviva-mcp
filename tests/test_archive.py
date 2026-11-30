import os
from pathlib import Path
import pytest
from classeviva_mcp.archive import Archive, validated_file, infer_subject
from classeviva_mcp.client import CVError

def test_archive_containment_modes_dedup_conflicts(tmp_path):
    a=Archive(tmp_path)
    p=a.save(('Comunicazioni',),'123','../../evil.pdf',b'%PDF-test')
    assert Path(p).parent==tmp_path/'Comunicazioni'
    assert Path(p).stat().st_mode & 0o777==0o600
    assert Path(p).parent.stat().st_mode & 0o777==0o700
    assert a.save(('Comunicazioni',),'123','../../evil.pdf',b'%PDF-test')==p
    q=a.save(('Comunicazioni',),'123','../../evil.pdf',b'%PDF-other')
    assert q!=p and Path(p).read_bytes()==b'%PDF-test'
    for parts in [('..',),('Other',),('Materiale didattico','../bad')]:
        with pytest.raises(CVError): a.save(parts,'1','a',b'x')

def test_symlink_ancestor_and_target_rejected(tmp_path):
    root=tmp_path/'vault'; root.mkdir(); outside=tmp_path/'outside'; outside.mkdir()
    (root/'Comunicazioni').symlink_to(outside,target_is_directory=True)
    with pytest.raises(CVError): Archive(root).save(('Comunicazioni',),'1','a',b'x')
    assert not list(outside.iterdir())

def test_binary_validation_and_subject_ambiguity():
    with pytest.raises(CVError): validated_file(b'<html>login</html>','application/pdf')
    assert validated_file(b'%PDF-1.4\n','application/pdf')=='.pdf'
    subjects=[{'description':'INFORMATICA','teachers':[{'teacherName':'MARIO ROSSI'}]},{'description':'EDUCAZIONE CIVICA','teachers':[{'teacherName':'ROSSI MARIO'}]}]
    assert infer_subject({'teacherName':'ROSSI MARIO','name':'algoritmi'},subjects)=='INFORMATICA'
    assert infer_subject({'teacherName':'ROSSI MARIO','name':'Primo soccorso'},subjects)=='EDUCAZIONE CIVICA'
    assert infer_subject({'name':'unknown'},subjects)=='Da classificare'

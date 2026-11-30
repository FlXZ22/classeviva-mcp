from pathlib import Path

from classeviva_mcp.archive import Archive
from classeviva_mcp.files import Files


def test_long_pdf_filename_preserves_pdf_extension(tmp_path):
    p = Archive(tmp_path).save(('Comunicazioni',), '42', 'Titolo ' * 40 + '.pdf', b'%PDF-1.7\n')
    assert Path(p).suffix == '.pdf'
    assert len(Path(p).name.encode()) <= 255


def test_notice_office_attachment_preserves_original_extension(tmp_path):
    class Source:
        def read(self, name, **params):
            if name == 'notices':
                return {'items': [{'pubId': 1, 'evtCode': 'CF', 'attachments': [{'attachNum': 1, 'fileName': 'autorizzazione.docx'}]}]}
            return {'body': b'PK\x03\x04' + b'office-content', 'content_type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
    result = Files(Source(), Archive(tmp_path)).save_notice('1')
    assert result['complete'] is True
    assert Path(result['attachments'][0]).suffix == '.docx'

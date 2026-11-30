import pytest
from classeviva_mcp.archive import Archive
from classeviva_mcp.client import CVError
from classeviva_mcp.files import Files


def test_invalid_didactics_response_is_error_not_empty_archive(tmp_path):
    class Source:
        def read(self, name, **kwargs):
            return {'error': 'upstream-error'} if name == 'didactics' else {'subjects': []}
    files = Files(Source(), Archive(tmp_path))
    with pytest.raises(CVError):
        files.materials()


def test_sync_can_resume_after_first_twenty_notices(tmp_path):
    class Source:
        def read(self, name, **kwargs):
            assert name == 'notices'
            return {'items': [{'pubId': i, 'pubDT': f'2026-11-{i:02d}', 'attachments': []} for i in range(1, 26)]}
    files = Files(Source(), Archive(tmp_path))
    result = files.sync('comunicazioni', 20, offset=20)
    assert result['processed'] == 5
    assert [row['id'] for row in result['results']] == [5, 4, 3, 2, 1]
    assert result['total'] == 25
    assert result['has_more'] is False
    assert result['next_offset'] is None

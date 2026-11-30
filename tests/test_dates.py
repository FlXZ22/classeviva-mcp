import pytest
from classeviva_mcp.client import CVError
from classeviva_mcp.service import dates

def test_compact_dates_rejected_not_silently_normalized():
    with pytest.raises(CVError): dates('20261123','2026-11-23')

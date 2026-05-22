import os
from rodok.report_parser import parse_report

def test_parse_report():
    fixture_path = os.path.join(os.path.dirname(__file__), 'fixtures', 'sample_report.md')
    tasks = parse_report(fixture_path)
    
    assert len(tasks) == 2
    assert tasks[0].priority == "CRITICAL"
    assert tasks[0].id == 1
    assert "ContextBuilder" in tasks[0].description
    assert tasks[1].priority == "HIGH"
    assert tasks[1].id == 2

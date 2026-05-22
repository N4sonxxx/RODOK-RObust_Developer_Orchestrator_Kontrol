from rodok.patcher import extract_patch

def test_extract_patch():
    raw_output = """Here is your patch:
```diff
--- a/file.py
+++ b/file.py
@@ -1 +1 @@
-print('hello')
+print('hello world')
```
Hope this helps!
"""
    patch = extract_patch(raw_output)
    assert patch.startswith("--- a/file.py")
    assert patch.endswith("+print('hello world')")
    
    # Test without markdown
    raw_output_2 = """--- a/file.py
+++ b/file.py
@@ -1 +1 @@
-print('hello')
+print('hello world')"""
    patch_2 = extract_patch(raw_output_2)
    assert patch_2.startswith("--- a/file.py")

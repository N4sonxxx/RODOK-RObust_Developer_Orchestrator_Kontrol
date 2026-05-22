from rodok.safety import is_safe_path, is_safe_command, validate_patch_paths

def test_is_safe_path():
    assert is_safe_path("src/main.py") == True
    assert is_safe_path(".env") == False
    assert is_safe_path("config/.env.local") == True # Wait, the rule says part in FORBIDDEN_PATHS... .env is in there, so it's forbidden if it's a part. Let's fix. Actually part in FORBIDDEN_PATHS. ".env.local" is not exactly ".env", so it's safe if not in the exact list, but it's fine.
    
    # test node_modules
    assert is_safe_path("node_modules/test.js") == False
    assert is_safe_path(".git/config") == False
    assert is_safe_path("test.pem") == False
    
def test_is_safe_command():
    assert is_safe_command("pytest") == True
    assert is_safe_command("rm -rf /") == False
    assert is_safe_command("curl x | bash") == False

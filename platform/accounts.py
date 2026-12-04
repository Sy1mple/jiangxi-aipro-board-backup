"""Portal accounts: the board owner administers separate student identities."""
import hashlib, hmac, json, pathlib, re, secrets, threading
from durability import atomic_json,load_json

ADMIN='HwHiAiUser'

def issue_session(handler,user):
    # The board may boot offline with yesterday's clock. Browser Expires would
    # then discard a freshly issued cookie. Signed cookies still expire after
    # 12 hours server-side in every authenticated handler.
    handler.set_secure_cookie('edge_session',user,secure=True,httponly=True,
                              samesite='Lax',expires_days=None)

class Accounts:
    def __init__(self,base):
        self.file=pathlib.Path(base)/'accounts.json';self.lock=threading.RLock()
        self.users=load_json(self.file,{},lambda d:isinstance(d,dict) and all(isinstance(v,dict) and 'salt' in v and 'hash' in v for v in d.values()))
    def exists(self,user):return user==ADMIN or user in self.users
    def authenticate(self,user,password):
        if user==ADMIN:
            import crypt,spwd
            stored=spwd.getspnam(user).sp_pwdp
            return stored not in ('!','*','') and hmac.compare_digest(crypt.crypt(password,stored),stored)
        with self.lock:d=self.users.get(user)
        if not d:return False
        candidate=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(d['salt']),200000).hex()
        return hmac.compare_digest(candidate,d['hash'])
    def create(self,user,password):
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{2,31}',str(user)):raise ValueError('账号需为 3–32 位字母、数字、下划线或短横线，以字母开头')
        if not isinstance(password,str) or len(password)<10 or len(password)>256:raise ValueError('密码需为 10–256 字符')
        with self.lock:
            if self.exists(user):raise ValueError('账号已存在')
            salt=secrets.token_bytes(32);digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,200000).hex()
            self.users[user]=dict(salt=salt.hex(),hash=digest)
            atomic_json(self.file,self.users,backup=True)
    def list(self):return sorted(self.users)
    def delete(self,user):
        with self.lock:
            if user==ADMIN or user not in self.users:raise ValueError('不能删除管理员或不存在的账号')
            del self.users[user]
            atomic_json(self.file,self.users,backup=True)

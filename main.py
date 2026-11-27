import os, re, json, hmac, hashlib, secrets, base64, time
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Integer, Text, DateTime, ForeignKey, UniqueConstraint, select, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./stocks.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

SECRET_KEY = os.getenv("SECRET_KEY", "local-dev-change-this-secret-before-deploy")
if SECRET_KEY == "local-dev-change-this-secret-before-deploy" and os.getenv("RENDER"):
    raise RuntimeError("請在部署環境設定 SECRET_KEY")

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    salt: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Favorite(Base):
    __tablename__ = "favorites"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = mapped_column(String(12))
    market: Mapped[str] = mapped_column(String(10), default="TWSE")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    __table_args__ = (UniqueConstraint("user_id", "symbol", name="uq_user_symbol"),)

Base.metadata.create_all(engine)

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def password_hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 240_000).hex()

def make_token(user_id: int) -> str:
    payload = f"{user_id}:{int(time.time()) + 60*60*24*30}"
    sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}:{sig}".encode()).decode()

def read_token(token: str) -> int:
    try:
        decoded = base64.urlsafe_b64decode(token.encode()).decode()
        uid, exp, sig = decoded.split(":")
        payload = f"{uid}:{exp}"
        expected = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected) or int(exp) < int(time.time()):
            raise ValueError()
        return int(uid)
    except Exception:
        raise HTTPException(401, "登入已失效，請重新登入")

def current_user(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "請先登入")
    uid = read_token(authorization[7:])
    user = db.get(User, uid)
    if not user: raise HTTPException(401, "帳號不存在")
    return user

app = FastAPI(title="台股收藏與行情觀察站", version="1.0.0")

class AuthIn(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_]+$")
    password: str = Field(min_length=8, max_length=100)

class FavoriteIn(BaseModel):
    symbol: str = Field(min_length=4, max_length=6, pattern=r"^[0-9A-Z]+$")
    market: str = Field(default="AUTO", pattern=r"^(AUTO|TWSE|TPEX)$")
    note: str = Field(default="", max_length=1000)

class NoteIn(BaseModel):
    note: str = Field(max_length=1000)

@app.post("/api/register")
def register(data: AuthIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(409, "此帳號已被使用")
    salt = secrets.token_bytes(16)
    user = User(username=data.username, salt=salt.hex(), password_hash=password_hash(data.password, salt))
    db.add(user); db.commit(); db.refresh(user)
    return {"token": make_token(user.id), "username": user.username}

@app.post("/api/login")
def login(data: AuthIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == data.username))
    if not user or not hmac.compare_digest(user.password_hash, password_hash(data.password, bytes.fromhex(user.salt))):
        raise HTTPException(401, "帳號或密碼錯誤")
    return {"token": make_token(user.id), "username": user.username}

async def fetch_json(url: str):
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent":"Mozilla/5.0 TaiwanStockWatch/1.0"}) as client:
        r = await client.get(url)
        r.raise_for_status()
        return r.json()

async def get_market_data(symbol: str, market: str = "AUTO"):
    # Official TWSE OpenAPI: daily quote and P/E, dividend yield, P/B.
    errors = []
    if market in ("AUTO", "TWSE"):
        try:
            quotes, ratios = await __import__("asyncio").gather(
                fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"),
                fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL")
            )
            q = next((x for x in quotes if str(x.get("證券代號","")).strip() == symbol), None)
            p = next((x for x in ratios if str(x.get("Code","")).strip() == symbol), None)
            if q:
                return {
                    "symbol": symbol, "name": q.get("證券名稱",""),
                    "market": "上市", "date": q.get("資料日期") or q.get("日期"),
                    "price": q.get("收盤價"), "change": q.get("漲跌價差"),
                    "volume": q.get("成交股數"), "transactions": q.get("成交筆數"),
                    "high": q.get("最高價"), "low": q.get("最低價"),
                    "open": q.get("開盤價"),
                    "pe": p.get("本益比") if p else None,
                    "dividend_yield": p.get("殖利率(%)") if p else None,
                    "pb": p.get("股價淨值比") if p else None,
                    "source": "臺灣證券交易所 OpenAPI"
                }
            errors.append("TWSE 找不到此代號")
        except Exception as e: errors.append("TWSE：" + str(e)[:100])
    if market in ("AUTO", "TPEX"):
        try:
            # TPEx official open data endpoint; field names can evolve.
            rows = await fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes")
            q = next((x for x in rows if str(x.get("SecuritiesCompanyCode") or x.get("Code") or x.get("代號") or "").strip() == symbol), None)
            if q:
                def pick(*keys):
                    return next((q.get(k) for k in keys if q.get(k) not in (None, "")), None)
                return {
                    "symbol": symbol, "name": pick("CompanyName","Name","公司名稱","名稱") or "",
                    "market": "上櫃", "date": pick("Date","資料日期","日期"),
                    "price": pick("Close","ClosingPrice","收盤價"),
                    "change": pick("Change","漲跌","漲跌價差"),
                    "volume": pick("TradingShares","TradingVolume","成交股數"),
                    "transactions": pick("Transaction","Transactions","成交筆數"),
                    "high": pick("High","最高價"), "low": pick("Low","最低價"),
                    "open": pick("Open","開盤價"),
                    "pe": None, "dividend_yield": None, "pb": None,
                    "source": "櫃買中心 OpenAPI"
                }
            errors.append("TPEx 找不到此代號")
        except Exception as e: errors.append("TPEx：" + str(e)[:100])
    raise HTTPException(404, "查無此股票或來源暫時無法取得。 " + "；".join(errors))

@app.get("/api/stock/{symbol}")
async def stock(symbol: str, market: str = "AUTO", user: User = Depends(current_user)):
    if not re.fullmatch(r"[0-9A-Z]{4,6}", symbol.upper()): raise HTTPException(400, "股票代號格式錯誤")
    return await get_market_data(symbol.upper(), market)

@app.get("/api/favorites")
async def favorites(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Favorite).where(Favorite.user_id == user.id).order_by(Favorite.created_at.desc())).all()
    output = []
    for f in rows:
        output.append({"id":f.id,"symbol":f.symbol,"market":f.market,"note":f.note,"created_at":f.created_at.isoformat()})
    return output

@app.post("/api/favorites")
async def add_favorite(data: FavoriteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    symbol = data.symbol.upper()
    if db.scalar(select(Favorite).where(Favorite.user_id==user.id, Favorite.symbol==symbol)):
        raise HTTPException(409, "這檔股票已在收藏清單")
    # Validate it exists before saving.
    await get_market_data(symbol, data.market)
    row = Favorite(user_id=user.id, symbol=symbol, market=data.market, note=data.note)
    db.add(row); db.commit(); db.refresh(row)
    return {"id":row.id,"symbol":row.symbol,"market":row.market,"note":row.note}

@app.patch("/api/favorites/{favorite_id}")
def update_favorite(favorite_id: int, data: NoteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(Favorite).where(Favorite.id==favorite_id, Favorite.user_id==user.id))
    if not row: raise HTTPException(404, "找不到收藏項目")
    row.note=data.note; db.commit()
    return {"ok":True}

@app.delete("/api/favorites/{favorite_id}")
def delete_favorite(favorite_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(Favorite).where(Favorite.id==favorite_id, Favorite.user_id==user.id))
    if not row: raise HTTPException(404, "找不到收藏項目")
    db.delete(row); db.commit()
    return {"ok":True}

@app.get("/api/health")
def health():
    return {"ok":True,"time":datetime.now(timezone.utc).isoformat()}

app.mount("/static", StaticFiles(directory=os.path.join(APP_DIR,"app","static")), name="static")
@app.get("/")
def home():
    return FileResponse(os.path.join(APP_DIR,"app","static","index.html"))

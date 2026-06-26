from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime

# ==========================================
# ১. শুধুমাত্র রেফারেল ফায়ারবেস কানেকশন
# ==========================================
try:
    cred = credentials.Certificate("referral-credentials.json")
    firebase_admin.initialize_app(cred)
    ref_db = firestore.client()
    print("✅ Referral Firebase Connected Successfully!")
except Exception as e:
    print("❌ Firebase Connection Error:", e)

# FastAPI অ্যাপ চালু করা
app = FastAPI(title="RaghuStock Referral Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ডেটা মডেল
class RefLoginRequest(BaseModel):
    uid: str
    email: str
    name: str | None = "User"
    referredBy: str | None = None

class DeductRequest(BaseModel):
    uid: str
    amount: float

@app.get("/")
# 🚀 Render কে সজাগ রাখার জন্য স্পেশাল লাইটওয়েট রুট
@app.get("/ping", response_class=PlainTextResponse)
def ping():
    return "OK"
def root():
    return {"message": "Referral Backend is Running 100% Perfectly!"}

# ==========================================
# 🚀 API 1: ৩-প্রজন্মের (3-Tier) রেফারেল লজিক
# ==========================================
@app.post("/api/referral/process")
async def process_referral(req: RefLoginRequest):
    try:
        user_ref = ref_db.collection("users").document(req.uid)
        user_doc = user_ref.get()

        # ইউজার আগে থেকেই থাকলে কোনো বোনাস পাবে না (অ্যান্টি-চিট)
        if user_doc.exists:
            return {"success": True, "message": "Old user, no bonus added."}

        # অ্যাডমিনের রেফারেল সেটিংস লোড করা
        settings_doc = ref_db.collection("admin").document("settings").get()
        settings = settings_doc.to_dict() if settings_doc.exists else {}
        
        is_active = settings.get("isActive", True)
        sign_up_bonus = float(settings.get("signUpBonus", 0))
        gen1_reward = float(settings.get("gen1Reward", 0))
        gen2_reward = float(settings.get("gen2Reward", 0))
        gen3_reward = float(settings.get("gen3Reward", 0))

        actual_referred_by = None

        # যদি রেফারেল সিস্টেম চালু থাকে এবং ইউজার কারো লিংকে ক্লিক করে আসে
        if is_active and req.referredBy and req.referredBy != req.uid:
            gen1_uid = req.referredBy
            gen1_ref = ref_db.collection("users").document(gen1_uid)
            gen1_doc = gen1_ref.get()

            if gen1_doc.exists:
                actual_referred_by = gen1_uid
                gen2_uid = gen1_doc.to_dict().get("referredBy")

                # Gen 1 কে বোনাস দেওয়া
                if gen1_reward > 0:
                    gen1_ref.update({"balance": firestore.Increment(gen1_reward), "gen1Count": firestore.Increment(1)})
                
                # Gen 2 কে বোনাস দেওয়া
                if gen2_uid:
                    gen2_ref = ref_db.collection("users").document(gen2_uid)
                    if gen2_ref.get().exists:
                        gen3_uid = gen2_ref.get().to_dict().get("referredBy")
                        if gen2_reward > 0:
                            gen2_ref.update({"balance": firestore.Increment(gen2_reward), "gen2Count": firestore.Increment(1)})

                        # Gen 3 কে বোনাস দেওয়া
                        if gen3_uid and gen3_reward > 0:
                            gen3_ref = ref_db.collection("users").document(gen3_uid)
                            if gen3_ref.get().exists:
                                gen3_ref.update({"balance": firestore.Increment(gen3_reward), "gen3Count": firestore.Increment(1)})

        # নতুন ইউজারের ডাটাবেস তৈরি করা (Sign-up Bonus সহ)
        user_ref.set({
            "email": req.email,
            "name": req.name,
            "balance": sign_up_bonus if is_active else 0,
            "referredBy": actual_referred_by,
            "gen1Count": 0, "gen2Count": 0, "gen3Count": 0,
            "joinedAt": datetime.now().isoformat()
        })

        return {"success": True, "message": "Referral perfectly processed!"}

    except Exception as e:
        return {"success": False, "error": str(e)}

# ==========================================
# 🚀 API 2: ব্যালেন্স ট্রান্সফারের সময় সিকিউরভাবে টাকা কাটা
# ==========================================
@app.post("/api/referral/deduct")
async def deduct_referral(req: DeductRequest):
    try:
        user_ref = ref_db.collection("users").document(req.uid)
        doc_snap = user_ref.get()
        
        if not doc_snap.exists:
            return {"success": False, "error": "User not found"}
        
        curr_bal = float(doc_snap.to_dict().get("balance", 0))
        if curr_bal < req.amount:
            return {"success": False, "error": "Insufficient balance"}
            
        user_ref.update({"balance": firestore.Increment(-req.amount)})
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime

# ==========================================
# ১. শুধুমাত্র রেফারেল ফায়ারবেস কানেকশন
# ==========================================
try:
    # এটি শুধু আপনার referral-credentials.json ফাইলটি ব্যবহার করবে
    cred = credentials.Certificate("referral-credentials.json")
    if not firebase_admin._apps:
        firebase_admin.initialize_app(cred)
    ref_db = firestore.client()
    print("✅ Referral Firebase Connected Successfully!")
except Exception as e:
    print("❌ Referral Firebase Connection Error:", e)

# FastAPI অ্যাপ চালু করা
app = FastAPI(title="RaghuStock Referral Microservice")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# ২. Data Models
# ==========================================
class RefLoginRequest(BaseModel):
    uid: str
    email: str
    name: str | None = "User"
    referredBy: str | None = None

class RefTransferRequest(BaseModel):
    uid: str
    amount: float

# ==========================================
# 🚀 API Routes
# ==========================================

# ক্রন-জব (Cron-job.org) এর জন্য স্পেশাল লাইটওয়েট রুট
@app.get("/ping", response_class=PlainTextResponse)
def ping():
    return "OK"

@app.get("/")
def root():
    return {"message": "RaghuStock Referral Backend is Running 100% Perfectly!"}

# ==========================================
# 🚀 API 1: ৩-প্রজন্মের (3-Tier) রেফারেল লজিক
# ==========================================
@app.post("/api/referral/process")
async def process_referral(req: RefLoginRequest):
    try:
        user_ref = ref_db.collection("users").document(req.uid)
        user_doc = user_ref.get()

        settings_doc = ref_db.collection("admin").document("settings").get()
        settings = settings_doc.to_dict() if settings_doc.exists else {}
        
        is_active = settings.get("isActive", True)
        sign_up_bonus = float(settings.get("signUpBonus", 0))
        gen1_reward = float(settings.get("gen1Reward", 0))
        gen2_reward = float(settings.get("gen2Reward", 0))
        gen3_reward = float(settings.get("gen3Reward", 0))

        actual_referred_by = None

        if user_doc.exists:
            existing_data = user_doc.to_dict()
            if existing_data.get("referredBy"):
                return {"success": True, "message": "User already processed referral."}
            else:
                actual_referred_by = req.referredBy
        else:
            actual_referred_by = req.referredBy

        if is_active and actual_referred_by and actual_referred_by != req.uid:
            gen1_uid = actual_referred_by
            gen1_ref = ref_db.collection("users").document(gen1_uid)
            gen1_doc = gen1_ref.get()

            # যদি রেফারকারীর অ্যাকাউন্ট না থাকে, তবে অটোমেটিক তৈরি করে নেওয়া হবে
            if not gen1_doc.exists:
                gen1_ref.set({
                    "email": "Unknown (Auto-created)",
                    "name": "Referrer",
                    "balance": 0,
                    "referredBy": None,
                    "gen1Count": 0, "gen2Count": 0, "gen3Count": 0,
                    "joinedAt": datetime.now().isoformat()
                })
            
            gen1_doc = gen1_ref.get() 
            
            if gen1_doc.exists:
                gen1_data = gen1_doc.to_dict()
                gen2_uid = gen1_data.get("referredBy")

                if gen1_reward > 0:
                    gen1_ref.update({"balance": firestore.Increment(gen1_reward), "gen1Count": firestore.Increment(1)})
                
                if gen2_uid:
                    gen2_ref = ref_db.collection("users").document(gen2_uid)
                    if gen2_ref.get().exists:
                        gen3_uid = gen2_ref.get().to_dict().get("referredBy")
                        if gen2_reward > 0:
                            gen2_ref.update({"balance": firestore.Increment(gen2_reward), "gen2Count": firestore.Increment(1)})

                        if gen3_uid and gen3_reward > 0:
                            gen3_ref = ref_db.collection("users").document(gen3_uid)
                            if gen3_ref.get().exists:
                                gen3_ref.update({"balance": firestore.Increment(gen3_reward), "gen3Count": firestore.Increment(1)})

        # নতুন ইউজারের ডাটা সেভ করা
        if user_doc.exists:
            user_ref.update({"referredBy": actual_referred_by})
        else:
            user_ref.set({
                "email": req.email,
                "name": req.name,
                "balance": sign_up_bonus if is_active else 0,
                "referredBy": actual_referred_by,
                "gen1Count": 0, "gen2Count": 0, "gen3Count": 0,
                "joinedAt": datetime.now().isoformat()
            })

        return {"success": True, "message": "Referral processed successfully."}

    except Exception as e:
        print("Referral Error:", e)
        return {"success": False, "error": str(e)}

# ==========================================
# 🚀 API 2: ব্যালেন্স ট্রান্সফারের সময় সিকিউরভাবে টাকা কাটা
# ==========================================
@app.post("/api/referral/deduct")
async def deduct_referral(req: RefTransferRequest):
    try:
        user_ref = ref_db.collection("users").document(req.uid)
        doc_snap = user_ref.get()
        
        if not doc_snap.exists:
            return {"success": False, "error": "User not found in referral database."}
        
        curr_bal = float(doc_snap.to_dict().get("balance", 0))
        
        settings_doc = ref_db.collection("admin").document("settings").get()
        min_transfer = float(settings_doc.to_dict().get("minTransferAmount", 10.0)) if settings_doc.exists else 10.0

        if req.amount < min_transfer:
            return {"success": False, "error": f"Minimum transfer amount is {min_transfer} BDT."}

        if curr_bal < req.amount:
            return {"success": False, "error": "Insufficient referral balance. হ্যাকিং এর চেষ্টা করবেন না!"}
            
        # ⚠️ সিকিউর ভাবে রেফারেল ডাটাবেস থেকে টাকা মাইনাস করা
        user_ref.update({"balance": firestore.Increment(-req.amount)})
        
        return {"success": True, "message": "Balance deducted successfully from referral DB."}
        
    except Exception as e:
        return {"success": False, "error": str(e)}

import requests, os, hashlib, hmac, urllib.parse
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from datetime import timedelta
from dotenv import load_dotenv
from django.http import HttpResponseRedirect, JsonResponse
from .forms import CustomUserCreationForm
from .models import Subscription

# ========================================
# 🔹 CONFIG
# ========================================
AUDIOUS_SEARCH_URL = "https://api.audius.co/v1/tracks/search"
load_dotenv()

VNP_URL = os.getenv("VNP_URL", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")
VNP_TMN_CODE = os.getenv("VNP_TMN_CODE", "")
VNP_HASH_SECRET = os.getenv("VNP_HASH_SECRET", "")
VNP_RETURN_URL = os.getenv("VNP_RETURN_URL", "http://127.0.0.1:8080/upgrade/confirm/")

# ========================================
# 🔹 HOME PAGE
# ========================================
def home(request):
    query = request.GET.get("q", "").strip() or "Lofi"
    genres = ["Lofi", "Pop", "Rock", "Chill", "EDM", "HipHop", "Jazz", "Acoustic"]
    songs = []

    try:
        params = {"query": query, "app_name": "musicapp", "limit": 40}
        resp = requests.get(AUDIOUS_SEARCH_URL, params=params, timeout=8)
        data = resp.json()
        for item in data.get("data", []):
            art = item.get("artwork") or {}
            artwork = (
                art.get("1000x1000")
                or art.get("600x600")
                or art.get("300x300")
                or art.get("150x150")
                or ""
            )
            artist = (item.get("user") or {}).get("name", "Unknown Artist")
            songs.append({
                "id": item.get("id"),
                "title": item.get("title", "Unknown"),
                "artist": artist,
                "image": artwork,
            })
    except Exception as e:
        print("Audius API error:", e)

    # Check subscription
    sub = None
    if request.user.is_authenticated:
        sub = Subscription.objects.filter(user=request.user).first()

    return render(request, "home.html", {
        "songs": songs,
        "query": query,
        "genres": genres,
        "sub": sub
    })


# ========================================
# 🔹 LOGIN / REGISTER / LOGOUT
# ========================================
def login_views(request):
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect("home")
        else:
            messages.error(request, "Sai thông tin đăng nhập.")
    else:
        form = AuthenticationForm()
    return render(request, "login.html", {"form": form})


def register(request):
    if request.method == "POST":
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "🎉 Tạo tài khoản thành công!")
            return redirect("home")
        else:
            messages.error(request, "Có lỗi khi tạo tài khoản.")
    else:
        form = CustomUserCreationForm()
    return render(request, "register.html", {"form": form})


def logout_views(request):
    logout(request)
    messages.info(request, "Đã đăng xuất thành công.")
    return redirect("login")


# ========================================
# 🔹 PLAY TRACK — CHECK PREMIUM
# ========================================
@login_required
def play_track(request, track_id):
    sub = Subscription.objects.filter(user=request.user).first()
    is_premium = sub and sub.is_active

    api_url = f"https://discoveryprovider.audius.co/v1/tracks?id={track_id}&app_name=musicapp"
    try:
        resp = requests.get(api_url, timeout=8)
        data_json = resp.json()

        if "data" not in data_json or not data_json["data"]:
            return render(request, "error.html", {"message": "Không tìm thấy bài hát này."})

        data = data_json["data"][0]
        art = data.get("artwork") or {}
        artwork = art.get("1000x1000") or art.get("480x480") or ""
        artist = (data.get("user") or {}).get("name", "Unknown Artist")
        stream_url = f"https://discoveryprovider.audius.co/v1/tracks/{track_id}/stream"

        track = {
            "title": data.get("title", "Unknown"),
            "artist": artist,
            "image": artwork,
            "stream_url": stream_url,
            "is_premium": is_premium,
        }

        if not is_premium:
            return render(request, "ads.html", {"track": track})

        return render(request, "play_track.html", {"track": track})

    except Exception as e:
        print("Audius API error:", e)
        return render(request, "error.html", {"message": "Không thể kết nối API."})


# ========================================
# 🔹 UPGRADE FLOW (VNPAY READY)
# ========================================
@login_required
def upgrade_page(request):
    plans = [
        {"id": "month", "label": "1 Tháng", "price": 99000, "days": 30},
        {"id": "6months", "label": "6 Tháng", "price": 499000, "days": 180},
        {"id": "year", "label": "1 Năm", "price": 899000, "days": 365},
    ]
    terms = [
        "Nghe nhạc không quảng cáo, chất lượng lossless.",
        "Tải xuống bài hát không giới hạn.",
        "Không hoàn tiền cho chu kỳ đã thanh toán (bản demo).",
        "Khi thanh toán, bạn đồng ý với Điều khoản & Chính sách bảo mật.",
    ]
    return render(request, "upgrade.html", {"plans": plans, "terms": terms})


@login_required
def start_payment(request):
    if request.method != "POST":
        return redirect("upgrade_page")

    plan_id = request.POST.get("plan_id")
    plan_map = {
        "month": {"label": "1 Tháng", "price": 99000, "days": 30},
        "6months": {"label": "6 Tháng", "price": 499000, "days": 180},
        "year": {"label": "1 Năm", "price": 899000, "days": 365},
    }
    plan = plan_map.get(plan_id)
    if not plan:
        messages.error(request, "❌ Gói không hợp lệ.")
        return redirect("upgrade_page")

    # Lưu session
    request.session["pending_payment"] = plan

    # --- Chuẩn bị URL thanh toán VNPAY thật ---
    params = {
        "vnp_Version": "2.1.0",
        "vnp_Command": "pay",
        "vnp_TmnCode": VNP_TMN_CODE,
        "vnp_Amount": plan["price"] * 100,
        "vnp_CurrCode": "VND",
        "vnp_TxnRef": str(int(timezone.now().timestamp())),
        "vnp_OrderInfo": f"Thanh toan goi {plan['label']}",
        "vnp_Locale": "vn",
        "vnp_ReturnUrl": VNP_RETURN_URL,
        "vnp_IpAddr": "127.0.0.1",
        "vnp_CreateDate": timezone.now().strftime("%Y%m%d%H%M%S"),
    }

    query = urllib.parse.urlencode(sorted(params.items()))
    sign_data = hmac.new(VNP_HASH_SECRET.encode(), query.encode(), hashlib.sha512).hexdigest()
    payment_url = f"{VNP_URL}?{query}&vnp_SecureHash={sign_data}"

    return HttpResponseRedirect(payment_url)


@login_required
def confirm_payment(request):
    pending = request.session.get("pending_payment")
    if not pending:
        messages.error(request, "Không tìm thấy giao dịch đang chờ.")
        return redirect("upgrade_page")

    user = request.user
    sub, _ = Subscription.objects.get_or_create(user=user)
    sub.plan = f"PREMIUM ({pending['label']})"
    sub.is_active = True
    sub.start_date = timezone.now()
    sub.end_date = timezone.now() + timedelta(days=pending["days"])
    sub.save()

    if "pending_payment" in request.session:
        del request.session["pending_payment"]

    messages.success(request, f"🎉 Thanh toán thành công!")
    return render(request, "payment_success.html", {"user": user, "plan": sub.plan})


# ========================================
# 🔹 CHAT AI (TÂM TRẠNG)
# ========================================
@login_required
def chat_ai(request):
    """
    Gợi ý nhạc theo tâm trạng người dùng.
    """
    mood = request.GET.get("mood", "").lower()
    mood_map = {
        "vui": "Pop, EDM, Dance",
        "buồn": "Lofi, Ballad, Acoustic",
        "cô đơn": "Lofi, Indie, Sad Chill",
        "tức giận": "Rock, Metal, Rap",
        "thư giãn": "Chill, Jazz, Ambient",
        "yêu": "Love songs, R&B, Acoustic",
        "mệt": "Chill, Lofi, Ambient",
    }

    suggestion = "Hmm... tôi chưa rõ tâm trạng bạn 😅, hãy nói 'tôi vui', 'tôi buồn' hoặc 'tôi mệt' nhé!"
    for key, genres in mood_map.items():
        if key in mood:
            suggestion = f"🎧 Có vẻ bạn đang {key}, tôi gợi ý bạn nghe: {genres}"
            break

    return JsonResponse({"reply": suggestion})

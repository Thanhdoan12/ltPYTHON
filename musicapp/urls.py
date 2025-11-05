from django.urls import path, include
from . import views

urlpatterns = [
    # 🏠 Trang chính
    path("", views.home, name="home"),

    # 👤 Auth (Đăng ký / Đăng nhập / Đăng xuất)
    path("register/", views.register, name="register"),
    path("login/", views.login_views, name="login"),
    path("logout/", views.logout_views, name="logout"),

    # ⚙️ Django auth mặc định (password reset, change password,...)
    path("accounts/", include("django.contrib.auth.urls")),
    path("chat-ai/", views.chat_ai, name="chat_ai"),

    # 🎧 Trang nghe nhạc
    path("track/<str:track_id>/", views.play_track, name="play_track"),

    # 💎 Flow nâng cấp Premium (3 bước)
    path("upgrade/", views.upgrade_page, name="upgrade_page"),                  # Trang điều khoản + chọn gói
    path("upgrade/start/", views.start_payment, name="start_payment"),          # Chọn phương thức thanh toán
    path("upgrade/confirm/", views.confirm_payment, name="confirm_payment"),    # Xác nhận thanh toán (mock)
]

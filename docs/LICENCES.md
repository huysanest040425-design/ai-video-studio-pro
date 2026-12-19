# Giấy phép thành phần · bản 0.1.5 (đọc từ metadata gói đã cài, 19/12/2026)

| Gói | Phiên bản | Giấy phép (SPDX) |
|---|---|---|
| PySide6_Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| pillow | 13.0.0 | MIT-CMU |
| pytest | 9.1.1 | MIT |
| pluggy | 1.7.0 | MIT |
| iniconfig | 2.3.1 | MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| Pygments | 2.21.0 | BSD-2-Clause |
| colorama (chỉ Windows, khi chạy kiểm thử) | 0.4.6 | BSD-3-Clause |
| FFmpeg (người dùng tự cài, không đóng gói kèm) | tùy bản | LGPL-2.1+ / GPL tùy bản build; libx264 là GPL-2.0+ |

Hash SHA256 từng gói Windows nằm trong `requirements.lock` và `requirements-test.lock`.

Nghĩa vụ trước khi phân phối EXE cho người khác (G6): PySide6/shiboken6 theo LGPL-3.0 (cho phép người dùng thay thư viện, kèm văn bản giấy phép); FFmpeg/libx264 GPL nếu đóng gói kèm. Bản hiện tại chỉ dùng nội bộ, không đóng gói kèm FFmpeg.
Font: dùng font có sẵn của Windows (Segoe UI/Arial/Tahoma); chưa rà điều khoản nhúng thương mại.
Tài sản DEMO (ảnh nền, nhạc) do phần mềm tự sinh, không có bản quyền bên thứ ba.

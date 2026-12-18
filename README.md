# Compliance Copilot

[![CI](https://github.com/Tynab/compliance-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Tynab/compliance-copilot/actions/workflows/ci.yml)

Trợ lý tuân thủ nội bộ cho doanh nghiệp nhiều tổ chức (multi-tenant): hỏi đáp trên tài liệu chính sách bằng RAG **chỉ trong phạm vi quyền của người hỏi**, quản lý kho tài liệu và kiểm tra luồng phê duyệt mua sắm.

## Tính năng

- **Hỏi đáp có kiểm soát quyền (secure RAG):** quyền theo tổ chức, phòng ban và vai trò được lọc *trước* khi tìm vector, rồi kiểm tra lại với cơ sở dữ liệu cho từng đoạn trả về. Câu trả lời kèm trích dẫn (tên tài liệu, số trang với PDF).
- **Kho tài liệu:** quản trị viên tải PDF, DOCX hoặc TXT, gắn phân loại và quyền truy cập; hệ thống trích xuất, chia đoạn, tạo embedding và lập chỉ mục ở nền. Có tìm kiếm, lọc, lập chỉ mục lại và xóa.
- **Kiểm tra phê duyệt mua sắm:** nhập nhà cung cấp, giá trị, thời hạn hợp đồng để biết cần những ai duyệt theo ma trận 2026.
- **Nhật ký (audit trail):** ghi lại câu hỏi, lượt tải, xóa tài liệu và kiểm tra phê duyệt theo từng tổ chức.
- **Hai chế độ trả lời:** trích nguyên văn đoạn liên quan (mặc định), hoặc để mô hình ngôn ngữ viết câu trả lời từ đúng các đoạn được phép khi đặt `ANSWER_MODEL`.

## Kiến trúc

```
compliance-copilot-fe/   Next.js 16 + React 19 (giao diện)
compliance-copilot-be/   FastAPI + SQLAlchemy (API, RAG, phân quyền)
  ├─ PostgreSQL          người dùng, metadata ACL, sổ tài liệu, các đoạn văn bản, nhật ký
  ├─ Pinecone / memory   vector, mỗi tổ chức một namespace
  ├─ S3 / ổ đĩa          file gốc, không công khai
  └─ OpenAI              embedding (và câu trả lời, nếu bật)
```

PostgreSQL là nguồn sự thật cho quyền truy cập. Vector store chỉ dùng để xếp hạng; mọi kết quả đều được đối chiếu lại với cơ sở dữ liệu trước khi đưa vào câu trả lời.

## Chạy nhanh bằng Docker Compose

```bash
docker compose up --build
```

- Giao diện: http://localhost:3000
- Tài liệu API (OpenAPI): http://localhost:8080/docs
- Tài khoản demo, mật khẩu `demo-password`:

| Email | Tổ chức | Phòng ban | Vai trò |
| --- | --- | --- | --- |
| `lan.procurement@acme.example` | acme-retail | procurement | quản trị viên, procurement_manager |
| `minh.finance@acme.example` | acme-retail | finance | finance_manager |
| `quang.engineering@acme.example` | acme-retail | engineering | requester |
| `hoa.finance@orion.example` | orion-health | finance | finance_manager |

Compose chạy ở chế độ phát triển: dữ liệu demo, vector store trong bộ nhớ, file lưu trên volume. Không có `OPENAI_API_KEY` thì API dùng embedding offline đơn giản (dựa trên từ khóa), đủ để thử các luồng. Muốn dùng embedding thật, đặt `OPENAI_API_KEY` (và `ANSWER_MODEL`, ví dụ `gpt-4o-mini`) trong file `.env` cạnh `docker-compose.yml`.

## Chạy từng phần khi phát triển

Backend (Python 3.12 hoặc 3.13):

```bash
cd compliance-copilot-be
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # để trống DATABASE_URL nếu muốn dùng SQLite
uvicorn app.main:app --reload --port 8080 --env-file .env
```

Frontend (Node 22):

```bash
cd compliance-copilot-fe
cp .env.example .env.local
npm ci
npm run dev                 # http://localhost:3000
```

## Kiểm thử

```bash
# Backend: lint, format, test (mặc định dùng SQLite tạm)
cd compliance-copilot-be
ruff check app tests && ruff format --check app tests && pytest -q
# Chạy cùng bộ test trên PostgreSQL
TEST_DATABASE_URL=postgresql://app:app@localhost:5432/compliance_test pytest -q

# Frontend
cd compliance-copilot-fe
npm run lint && npm run typecheck && npm test && npm run build
```

CI trên GitHub Actions chạy các bước trên (Python 3.12 và 3.13, PostgreSQL 16), kiểm tra lỗ hổng thư viện, rồi dựng toàn bộ stack bằng Docker Compose và gọi thử API.

## Biến môi trường chính

Danh sách đầy đủ nằm trong `compliance-copilot-be/.env.example` và `compliance-copilot-fe/.env.example`.

| Biến | Mặc định | Ghi chú |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `production` bật các kiểm tra an toàn khi khởi động |
| `DATABASE_URL` | SQLite trong `data/` | Production bắt buộc PostgreSQL |
| `JWT_SECRET` | giá trị dev | Production: chuỗi ngẫu nhiên ít nhất 32 ký tự |
| `CORS_ORIGINS` | `http://localhost:3000` | Không dùng `*` ở production |
| `SEED_DEMO_DATA` | bật ngoài production | API từ chối khởi động ở production nếu bật |
| `ALLOW_REGISTRATION` | `true` | Ai cũng tạo được tổ chức mới từ `/register`; đặt `false` để đóng |
| `STORAGE_BACKEND` | `local` (prod: `s3`) | S3 dùng IAM role của ECS, không cần khóa tĩnh |
| `VECTOR_STORE` | `memory` (prod: `pinecone`) | Index Pinecone dạng cosine, số chiều bằng `EMBEDDING_DIMENSIONS` |
| `OPENAI_API_KEY` | trống | Bắt buộc ở production |
| `ANSWER_MODEL` | trống | Trống thì trả lời bằng trích dẫn nguyên văn |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8080/api` | Nhúng vào bundle lúc build |
| `NEXT_PUBLIC_SHOW_DEMO_LOGIN` | `true` (image Docker: `false`) | Hiện gợi ý tài khoản demo ở trang đăng nhập |

## API

| Phương thức | Đường dẫn | Quyền |
| --- | --- | --- |
| `GET` | `/api/health` | công khai (503 khi mất kết nối DB) |
| `GET` | `/api/config` | công khai |
| `POST` | `/api/auth/login`, `/api/auth/register` | công khai (đăng nhập có giới hạn số lần thử) |
| `GET` | `/api/auth/me` | đã đăng nhập |
| `POST` | `/api/knowledge/ask` | đã đăng nhập |
| `GET` | `/api/documents`, `/api/documents/{id}` | đã đăng nhập, lọc theo quyền |
| `POST` | `/api/spend-check` | đã đăng nhập |
| `POST` | `/api/admin/documents` | quản trị viên (multipart, tối đa `MAX_UPLOAD_SIZE_MB`) |
| `POST` | `/api/admin/documents/{id}/reindex` | quản trị viên |
| `DELETE` | `/api/admin/documents/{id}` | quản trị viên |
| `POST` | `/api/admin/knowledge/ingest` | quản trị viên (nạp văn bản thuần) |
| `GET` | `/api/admin/audits` | quản trị viên |

Xác thực bằng header `Authorization: Bearer <token>`.

## Ghi chú bảo mật

- Ở production, API **từ chối khởi động** nếu JWT secret là giá trị mặc định hoặc quá ngắn, dữ liệu demo đang bật, dùng SQLite hoặc CORS là `*`. Trang `/docs` cũng bị tắt.
- Mật khẩu băm bằng bcrypt. Đăng nhập sai bị giới hạn theo IP và email; giới hạn này nằm trong bộ nhớ từng tiến trình, nên khi chạy nhiều bản nên thêm giới hạn ở load balancer. Khi đứng sau proxy, đặt `FORWARDED_ALLOW_IPS` để uvicorn đọc đúng IP người dùng.
- File tải lên được kiểm tra đuôi file và kích thước (đọc theo luồng), tên file được làm sạch, PDF mã hóa bị từ chối.
- Nội dung tài liệu được đưa vào prompt như dữ liệu, kèm chỉ dẫn bỏ qua mọi mệnh lệnh nằm trong tài liệu.
- Token đăng nhập lưu ở `localStorage` của trình duyệt cho đơn giản. Nếu triển khai rộng, nên chuyển sang cookie `HttpOnly`.
- `migrations/002_row_level_security.sql` là lớp bảo vệ bổ sung ở PostgreSQL. Ứng dụng hiện chưa đặt `app.current_tenant` nên **chưa áp dụng** file này; phân quyền được thực thi trong mã ứng dụng và có test bao phủ.

## Cấu trúc thư mục

```
.github/                 CI và Dependabot
docker-compose.yml       PostgreSQL + API + giao diện
compliance-copilot-be/
  app/                   API, RAG, phân quyền, lưu trữ, vector store
  migrations/            SQL bổ sung cho PostgreSQL
  tests/                 pytest
compliance-copilot-fe/
  app/                   các trang Next.js
  lib/                   gọi API, phiên đăng nhập, định dạng (có test Vitest)
```

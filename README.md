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
| `ENVIRONMENT` | `production` nếu để trống | `development`, `test` hoặc `production`. Để trống hay ghi sai đều tính là production, nên máy dev phải đặt `development` |
| `DATABASE_URL` | SQLite trong `data/` | Production bắt buộc PostgreSQL |
| `JWT_SECRET` | giá trị dev | Production: chuỗi ngẫu nhiên ít nhất 32 ký tự |
| `CORS_ORIGINS` | `http://localhost:3000` | Không dùng `*` ở production |
| `SEED_DEMO_DATA` | bật ngoài production | API từ chối khởi động ở production nếu bật |
| `ALLOW_REGISTRATION` | bật ngoài production, tắt ở production | Bật thì ai cũng tạo được tổ chức mới từ `/register` (giới hạn `REGISTER_RATE_LIMIT` lần mỗi giờ cho một IP) |
| `STORAGE_BACKEND` | `local` (prod: `s3`) | S3 dùng IAM role của ECS, không cần khóa tĩnh |
| `VECTOR_STORE` | `memory` (prod: `pinecone`) | Index Pinecone dạng cosine, số chiều bằng `EMBEDDING_DIMENSIONS` |
| `OPENAI_API_KEY` | trống | Bắt buộc ở production |
| `ANSWER_MODEL` | trống | Trống thì trả lời bằng trích dẫn nguyên văn |
| `AUDIT_LOG_QUESTIONS` | `true` | `false` thì nhật ký chỉ ghi độ dài câu hỏi, không ghi nội dung |
| `MAX_REQUEST_BODY_KB` | `512` | Giới hạn thân request JSON, kiểm tra trước khi đọc |
| `MAX_DOCUMENT_PAGES`, `MAX_DOCUMENT_CHARS`, `MAX_DOCUMENT_CHUNKS` | `1000`, `2000000`, `3000` | Trần nội dung một tài liệu được phép bung ra khi trích xuất |
| `STALE_PROCESSING_MINUTES` | `30` | Tài liệu đứng ở "đang xử lý" lâu hơn mức này được coi là bị gián đoạn và cho lập chỉ mục lại |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | IP của proxy đứng trước API, để uvicorn đọc đúng IP người dùng cho giới hạn đăng nhập |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8080/api` | Nhúng vào bundle lúc build |
| `NEXT_PUBLIC_SHOW_DEMO_LOGIN` | `false` (Compose: `true`) | Chỉ hiện gợi ý tài khoản demo khi đặt đúng `true` |

## API

| Phương thức | Đường dẫn | Quyền |
| --- | --- | --- |
| `GET` | `/api/health` | công khai (503 khi mất kết nối DB) |
| `GET` | `/api/config` | công khai |
| `POST` | `/api/auth/login`, `/api/auth/register` | công khai (có giới hạn số lần thử) |
| `GET` | `/api/auth/me` | đã đăng nhập |
| `POST` | `/api/knowledge/ask` | đã đăng nhập |
| `GET` | `/api/documents?limit=&offset=`, `/api/documents/{id}` | đã đăng nhập, lọc theo quyền (mặc định 200, tối đa 500 mỗi trang) |
| `POST` | `/api/spend-check` | đã đăng nhập |
| `POST` | `/api/admin/documents` | quản trị viên (multipart, tối đa `MAX_UPLOAD_SIZE_MB`) |
| `POST` | `/api/admin/documents/{id}/reindex` | quản trị viên |
| `DELETE` | `/api/admin/documents/{id}` | quản trị viên |
| `POST` | `/api/admin/knowledge/ingest` | quản trị viên (nạp văn bản thuần) |
| `GET` | `/api/admin/audits` | quản trị viên |

Xác thực bằng header `Authorization: Bearer <token>`. Riêng `POST /api/admin/documents` chỉ nhận token trong header, vì token được kiểm tra trước khi đọc file.

## Ghi chú bảo mật

- Ở production, API **từ chối khởi động** nếu JWT secret là giá trị mặc định hoặc quá ngắn, dữ liệu demo đang bật, dùng SQLite hoặc CORS là `*`. Trang `/docs` cũng bị tắt. Quên đặt `ENVIRONMENT` cũng được tính là production, nên không bao giờ lỡ chạy với secret mặc định.
- Mật khẩu băm bằng bcrypt và tối đa 72 byte (giới hạn của bcrypt). Đăng nhập bị giới hạn theo cặp IP và email, và theo IP trên mọi email (chống thử một mật khẩu cho nhiều tài khoản). Giới hạn nằm trong bộ nhớ từng tiến trình, nên khi chạy nhiều bản nên thêm giới hạn ở load balancer. Khi đứng sau proxy, đặt `FORWARDED_ALLOW_IPS` để uvicorn đọc đúng IP người dùng; nếu không, mọi người dùng chung một IP và có thể khóa lẫn nhau.
- Request tải file bị từ chối **trước khi đọc thân** nếu thiếu token hợp lệ hoặc vượt kích thước; request không khai báo độ dài bị cắt khi vượt giới hạn. File được kiểm tra đuôi, tên được làm sạch, PDF mã hóa bị từ chối, DOCX giải nén quá lớn bị từ chối, và nội dung trích xuất có trần số trang, ký tự và số đoạn.
- Xóa tài liệu đang lập chỉ mục không để lại vector: hàng trong DB bị xóa trước, và tiến trình lập chỉ mục kiểm tra lại sau khi ghi vector. Tài liệu kẹt vì máy chủ khởi động lại được đánh dấu lỗi để lập chỉ mục lại.
- Nội dung tài liệu và câu hỏi được đưa vào prompt trong thẻ riêng, mọi biến thể của thẻ (viết hoa, có dấu cách) bị loại khỏi dữ liệu, kèm chỉ dẫn bỏ qua mệnh lệnh nằm trong tài liệu.
- Token đăng nhập lưu ở `localStorage` của trình duyệt cho đơn giản; giao diện có Content-Security-Policy để hạn chế rủi ro XSS. Nếu triển khai rộng, nên chuyển sang cookie `HttpOnly`.
- Phân quyền giữa các tổ chức được thực thi trong mã ứng dụng (namespace Pinecone, bộ lọc ACL, kiểm tra lại trong DB) và có test bao phủ.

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

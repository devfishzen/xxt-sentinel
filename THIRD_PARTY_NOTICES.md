# Third-party notices

## xuexitong-cli

`app/chaoxing.py` is a trimmed and modified adaptation of the read-only
Chaoxing client from **DanMo661/xuexitong-cli** (upstream commit
`74b843ad4a3439a6ee5ba33f6a3288d9be6ed990`).

Source: https://github.com/DanMo661/xuexitong-cli

Only the login, course-list, homework-list, homework-detail, HTML parsing and
deadline-inference code paths were retained. The upstream desktop GUI,
material download, schedule, exam and notice features are not included.

MIT License

Copyright (c) Wu Jiale

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

---

## Python dependencies

- FastAPI — MIT
- Starlette — BSD-3-Clause
- Uvicorn — BSD-3-Clause
- Jinja2 — BSD-3-Clause
- Requests — Apache-2.0
- pycryptodome — BSD-2-Clause
- cryptography — Apache-2.0 OR BSD-3-Clause
- python-multipart — Apache-2.0
- tzdata — Apache-2.0

All dependencies are installed from PyPI at image build time. See each
package's metadata for the full license text.

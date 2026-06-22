# Installation Workaround (GitHub Rate Limit)

## Problem

`hermes skills install https://github.com/...` fails with:
```
Error: Could not fetch from any source.
Hint: GitHub API rate limit exhausted (unauthenticated: 60 requests/hour).
```

หรือ hermes binary ไม่อยู่ใน PATH และต้องหาที่อยู่เอง

## Solution: Manual Clone + Copy

### Step 1: Clone the repo

```bash
cd /tmp
git clone https://github.com/nathankbkk/hermes-investment-portfolio.git
```

### Step 2: Find the skill directory path

Skill directory อยู่ที่:
```
/home/hermeswebui/.hermes/profiles/<profile>/skills/
```

### Step 3: Copy the skill

```bash
# ตรวจสอบโครงสร้างก่อน
ls /tmp/hermes-investment-portfolio/

# Output:
# README.md
# investment-portfolio/   ← ชื่อ repo ≠ ชื่อ skill directory
#   ├── SKILL.md
#   ├── references/
#   └── scripts/

# Copy เฉพาะ inner directory
cp -r /tmp/hermes-investment-portfolio/investment-portfolio \
  /home/hermeswebui/.hermes/profiles/investment/skills/
```

### Step 4: Verify

```bash
hermes skills list
# หรือใช้ skills_list tool
```

Skill จะปรากฏใน list ทันที — reload ไม่จำเป็น

## Notes

- วิธีนี้ไม่ต้อง `hermes skills install` — ใช้ได้แม้ hermes CLI ไม่อยู่ใน PATH
- ถ้า repo มีโครงสร้าง `repo-name/skill-dir/` ให้ copy เฉพาะ `skill-dir/` (ไม่เอา repo root ด้วย)
- Skill ที่ copy ด้วยมือจะไม่ได้รับ `hermes skills update` — ต้อง update เองด้วย `git pull` ใน repo clone
- Profile path ต้องตรงกับ profile ที่ใช้งานอยู่ (ดูจาก system prompt หรือ `echo $HERMES_PROFILE`)
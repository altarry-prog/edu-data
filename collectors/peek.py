"""(임시) 전체 목록 파일의 꼴 보기"""
import collections, csv, io, re, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch
b, how = fetch.portal_file("https://www.data.go.kr/data/15062804/fileData.do")
print("받음", b and len(b), how, b[:8] if b else "")
if b:
    t = None
    for e in ("utf-8-sig", "cp949"):
        try: t = b.decode(e); break
        except UnicodeDecodeError: pass
    t = t or b.decode("cp949", "replace")
    rows = list(csv.DictReader(io.StringIO(t, newline="")))
    print("줄", len(rows)); print("칸", list(rows[0])); print("예", rows[0])
    print("유형", collections.Counter(r.get("목록유형") for r in rows))
    W = re.compile("교육|학교|학생|유치원|학원|평생학습|학습|늘봄|돌봄|교원|장학|대학|문해|독서")
    E = [r for r in rows if W.search(r.get("목록명", "")) or r.get("분류체계", "").startswith("교육")]
    print("교육", len(E), collections.Counter(r.get("목록유형") for r in E))
    for r in E:
        if r.get("목록유형") != "FILE":
            print("API|", "|".join(str(r.get(k, ""))[:70] for k in ("목록유형", "목록 URL", "기관명", "목록명", "분류체계", "다운로드_활용신청건수", "목록 수정일")))

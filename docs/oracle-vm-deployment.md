# 배포: Vercel(프론트) + Oracle Cloud Always Free VM(백엔드·DB)

이 문서는 **프론트엔드는 Vercel**, **FastAPI 백엔드와 PostgreSQL은 Oracle Cloud Infrastructure Always Free VM** 한 대에서 Docker Compose로 운영하는 구성을 기준으로 합니다.

> Oracle 이전은 계획 단계였으며 실제 운영 전환은 하지 않았습니다. 현재 비용상의 이유로 운영 서버가 중단되어 있고 향후 AWS 이전을 계획합니다. 이 문서는 Oracle 배포 예시로만 보존합니다.

Oracle Always Free의 Compute VM과 Block Volume은 홈 리전에 묶입니다. PostgreSQL 관리형 Always Free 서비스가 따로 있는 것이 아니라, 이 프로젝트에서는 VM 내부의 Postgres 컨테이너와 Docker named volume을 사용합니다.

## 0. 구조

```text
Browser ──HTTPS──▶ Vercel (Next.js)
    └── fetch/SSE ──HTTPS──▶ OCI VM Caddy :443
                              └── FastAPI backend :8000
                                  └── Postgres :5432 (internal only)
```

- API 공개 주소: `https://api.example.com/api/v1`
- Postgres 포트는 VM 외부에 열지 않습니다.
- 이미지 업로드와 오프닝 티어 캐시는 VM의 Docker volume에 저장합니다.
- Supabase와 Azure Blob은 비워 둡니다. 필요하면 레거시 원격 저장소로만 사용할 수 있습니다.

## 1. OCI VM 준비

1. OCI 홈 리전에 Always Free eligible Compute VM을 만듭니다.
2. Ubuntu 이미지를 권장합니다.
3. Ingress/Security List 또는 NSG에서 아래만 엽니다.

| Port | Source | Purpose |
|------|--------|---------|
| `22/tcp` | 내 IP | SSH |
| `80/tcp` | `0.0.0.0/0` | Caddy HTTP-01 인증서 발급/리다이렉트 |
| `443/tcp` | `0.0.0.0/0` | API HTTPS |

4. 도메인 DNS에 `A` 레코드를 추가합니다.

```text
api.example.com -> <OCI VM public IPv4>
```

Vercel 프로덕션 사이트가 HTTPS이므로 API도 HTTPS가 필요합니다. IP만으로 운영하면 브라우저 mixed content 또는 인증서 문제가 생기기 쉽습니다.

## 2. VM 패키지

VM에서 Docker Engine과 Compose plugin을 설치합니다. Ubuntu 기준 예시는 다음과 같습니다.

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
```

SSH를 다시 접속한 뒤 `docker compose version`이 동작하는지 확인합니다.

## 3. 환경 변수

VM에서 repo를 받은 뒤:

```bash
make oracle-env
vim deploy/oracle/.env.oracle
```

반드시 바꿀 값:

| 변수 | 예시 | 설명 |
|------|------|------|
| `FORESIGHT_API_HOST` | `api.example.com` | Caddy가 받을 API 도메인 |
| `LOCAL_UPLOADS_PUBLIC_BASE_URL` | `https://api.example.com` | 업로드 URL의 public base |
| `FORESIGHT_CORS_ORIGINS` | `https://your-project.vercel.app` | Vercel 프론트 origin. `*` 금지 |
| `POSTGRES_PASSWORD` | 긴 URL-safe 랜덤 문자열 | VM 내부 Postgres 비밀번호. URL에 들어가므로 영문/숫자/`-_.~` 권장 |
| `JWT_SECRET` | Vercel `AUTH_SECRET`과 동일 | 백엔드 JWT 검증 |
| `JWT_ISSUER` | `foresight.production` | 토큰 issuer |
| `LICHESS_USER_AGENT` | `ForesightChess/1.0 (+mail@example.com)` | Lichess 호출 식별자 |

`SUPABASE_*`, `AZURE_STORAGE_*`는 Oracle VM 로컬 저장소로 전환할 때 비워 둡니다.

## 4. 배포

```bash
make oracle-up
make oracle-logs
```

`docker-compose.oracle.yml`은 다음을 수행합니다.

- Postgres 16 컨테이너 시작
- 백엔드 이미지 빌드
- `alembic upgrade head` 실행
- FastAPI를 `--proxy-headers`로 실행
- Caddy가 `https://$FORESIGHT_API_HOST`로 TLS 종료 후 backend로 프록시

상태 확인:

```bash
make oracle-ps
curl -fsS https://api.example.com/health
curl -fsS https://api.example.com/api/v1/forum/posts?limit=1
```

## 5. Vercel 환경 변수

Vercel 프로젝트 → Settings → Environment Variables:

| Key | Value |
|-----|-------|
| `FORESIGHT_API_URL` | `https://api.example.com/api/v1` |
| `AUTH_URL` | `https://your-project.vercel.app` 또는 커스텀 프론트 도메인 |
| `AUTH_TRUST_HOST` | `true` |
| `AUTH_SECRET` | VM의 `JWT_SECRET`과 동일 |
| `BRIDGE_JWT_SECRET` | 선택. 쓰면 VM에도 같은 값 설정 |
| OAuth keys | Google/Discord/Lichess 설정값 |

변경 후 Vercel을 반드시 Redeploy 합니다. Preview 배포가 같은 API를 쓰면 Preview 환경에도 같은 `FORESIGHT_API_URL`을 넣습니다.

## 6. 데이터 백업

Postgres dump:

```bash
docker compose --env-file deploy/oracle/.env.oracle -f docker-compose.oracle.yml \
  exec db pg_dump -U foresight -d foresight > foresight.dump.sql
```

복원:

```bash
cat foresight.dump.sql | docker compose --env-file deploy/oracle/.env.oracle -f docker-compose.oracle.yml \
  exec -T db psql -U foresight -d foresight
```

업로드 파일은 `oracle_uploads` Docker volume에 있습니다. VM 스냅샷이나 `docker run --rm -v oracle_uploads:/data ... tar` 방식으로 별도 백업하세요.

## 7. 운영 체크리스트

- [ ] OCI Security List/NSG에 `80`, `443`만 공개
- [ ] Postgres `5432` 외부 비공개
- [ ] Vercel `FORESIGHT_API_URL`이 `https://<API_HOST>/api/v1`
- [ ] VM `FORESIGHT_CORS_ORIGINS`에 Vercel origin 포함
- [ ] VM `JWT_SECRET`과 Vercel `AUTH_SECRET` 일치
- [ ] `API_DOCS_ENABLED=false`
- [ ] 이미지 업로드 후 `/uploads/...` URL이 `https://<API_HOST>/uploads/...`로 접근 가능
- [ ] 정기 DB dump 또는 VM/volume 백업 정책 마련

## 8. 공식 참고

- [Oracle Always Free Resources](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm)
- [Oracle Always Free Compute / Block Volume details](https://docs.oracle.com/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

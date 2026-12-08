# CloudArchitecture: 서비스별 분리 RAG 고객센터 챗봇

클라우드 아키텍처 과제 프로젝트. 가상 쇼핑몰의 식품관과 패션관 고객센터 챗봇을 서비스별로 분리해 운영한다. 한 서비스에 문의가 몰려도 다른 서비스는 영향을 받지 않고, 각 챗봇은 자기 서비스의 규정만 근거로 답한다.

![아키텍처](docs/architecture.png)

## 주차별 과제

코드는 주차마다 쌓이는 하나의 서비스라 폴더를 나누지 않고, 주차가 끝날 때 git 태그를 붙인다. 태그를 누르면 그 주차 제출 시점의 코드를 볼 수 있다.

| 주차 | 과제 | 결과 | 코드 |
|---|---|---|---|
| 1주차 | 서비스 기획, AWS 아키텍처 설계 | 서비스 기획서, [구성도](docs/architecture.png) | 없음 (설계만) |
| 2주차 | AWS 환경, 개발 환경 구성 | 환경 구성 보고서. 테스트 API, CloudFormation 스택, Colab 배포 노트북 | [`week2` 태그](https://github.com/ChangSik88/CloudArchitecture/tree/week2) ([PR #1](https://github.com/ChangSik88/CloudArchitecture/pull/1)) |
| 3주차 | RAG 챗봇 MVP 구현, 디버깅 | 진행 중. KB 문서([PR #3](https://github.com/ChangSik88/CloudArchitecture/pull/3)), RAG API, 웹 화면, [week3_rag.ipynb](https://colab.research.google.com/github/ChangSik88/CloudArchitecture/blob/main/notebooks/week3_rag.ipynb) | `main` |
| 4주차 | 서비스 모니터링, 운영 결과 분석 | 진행 중. [계획](docs/week4-plan.md), CloudWatch 대시보드와 알람, 부하 시험, [week4_ops.ipynb](https://colab.research.google.com/github/ChangSik88/CloudArchitecture/blob/main/notebooks/week4_ops.ipynb) | 이 브랜치 |

## 구조

```
app/                FastAPI API (같은 이미지를 food, fashion 서비스에 배포). rag.py가 검색, 근거 판정, 답변 생성
web/                챗봇 웹 화면 (S3 + CloudFront로 배포, /api/*는 ALB로 전달)
Dockerfile          API 이미지
buildspec.yml       CodeBuild 이미지 빌드 설정
infra/stack.yaml    CloudFormation 스택 (VPC, ALB, ECS Fargate, IAM, S3, DynamoDB, CodeBuild, 서비스별 Bedrock KB + S3 Vectors, CloudFront)
notebooks/          Colab 배포 노트북 (deploy.ipynb: 2주차 테스트 API, week3_rag.ipynb: 3주차 RAG MVP, week4_ops.ipynb: 4주차 모니터링과 부하 시험)
kb/                 Knowledge Base에 넣을 자사 규정 (가상 기업 데일리온, 직접 작성)
  food/policy/      식품관 규정, FAQ, 법령 요지, 고객센터 안내
  fashion/policy/   패션관 규정, FAQ, 법령 요지, 고객센터 안내
  demo_cases/       시연 때 Colab으로 올리는 상담 사례 (처음 동기화에서 제외)
scripts/            AI Hub 사례 추출(결과 data/는 커밋하지 않음), KB 뷰어 생성
docs/               구성도, kb.html (KB 문서 뷰어, scripts/build_kb_viewer.py로 생성)
```

## 배포 (Colab)

1. [notebooks/deploy.ipynb를 Colab으로 연다](https://colab.research.google.com/github/ChangSik88/CloudArchitecture/blob/main/notebooks/deploy.ipynb).
2. Colab Secrets에 `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`를 넣는다.
3. 셀을 위에서부터 실행한다. 스택 생성(작업 0개) → CodeBuild 이미지 빌드 → 작업 2개로 확장 → 확인 테스트 순서다.
4. 끝나면 마지막 정리 셀로 스택을 지운다. ALB, 인터페이스 엔드포인트, Fargate 작업은 켜 둔 시간만큼 과금된다.

## API

| 경로 | 설명 |
|---|---|
| `GET /api/{food\|fashion}/health` | 상태 검사 |
| `GET /api/{food\|fashion}/info` | 응답한 작업의 가용 영역과 작업 ID |
| `POST /api/{food\|fashion}/log` | 자기 서비스 대화 기록 테이블에 쓰기 (`{"message": "..."}`) |
| `POST /api/{food\|fashion}/chat` | RAG 답변 (`{"question": "..."}`). 자기 KB 검색 → 최고 유사도가 `MIN_SCORE` 미만이거나 모델이 근거 없음으로 판단하면 고객센터 안내 → 답변, 출처(규정 우선), 대화 기록 쓰기 |
| `POST /api/{food\|fashion}/feedback` | 답변 평가를 같은 대화 기록에 붙임 (`{"id": "...", "rating": "up\|down"}`) |

## 로컬 실행

```bash
pip install -r app/requirements.txt
SERVICE_NAME=food uvicorn app.main:app --port 8000
curl localhost:8000/api/food/health
```

# 스킬 업데이트 초안 PR 설정

[Check skill sources](../.github/workflows/skill-source-check.yml)는 매일 한국 시간 오전 7시 27분에 실행되도록 예약되어 있습니다. 감시 대상이 바뀌면 Codex가 수정안을 만들고 별도 러너에서 테스트와 리뷰를 진행합니다. 검증을 통과하면 `main`을 대상으로 초안 PR을 엽니다. 병합과 배포는 담당자가 결정합니다.

## 1. 저장소 준비

- [Actions 설정](https://github.com/ROBOTIS-GIT/cyclo_ai/settings/actions)에서 **Workflow permissions → Allow GitHub Actions to create and approve pull requests**를 확인합니다. 워크플로는 GitHub가 제공하는 `GITHUB_TOKEN`으로 브랜치를 푸시하고 PR을 엽니다. 별도 개인 액세스 토큰은 필요 없습니다.
- 아래 설정을 준비한 뒤 워크플로와 관련 스크립트를 기본 브랜치 `main`에 병합합니다. 첫 자동 실행 전까지 설정을 마치기 어렵다면 병합 후 수동으로 조회만 실행할 수 있습니다.
- 비밀값은 [저장소 Secrets](https://github.com/ROBOTIS-GIT/cyclo_ai/settings/secrets/actions)에, 서명자 정보는 [저장소 Variables](https://github.com/ROBOTIS-GIT/cyclo_ai/settings/variables/actions)에 등록합니다. 이 워크플로는 별도 GitHub Environment를 선택하지 않습니다.

## 2. OpenAI API 키 등록

1. [OpenAI Platform](https://platform.openai.com/api-keys)에서 자동화에 사용할 프로젝트를 선택하고 API 키를 생성합니다.
2. 저장소 **Secrets → New repository secret**에서 이름을 `OPENAI_API_KEY`로 입력하고 키를 저장합니다.

[Codex GitHub Action](https://learn.chatgpt.com/docs/github-action)은 수정안 작성과 리뷰 과정에서 저장소 내용과 업스트림 변경분을 읽습니다. 조직에서 허용한 프로젝트를 사용하고 [API 과금과 사용 가능 크레딧](https://developers.openai.com/api/docs/quickstart)을 확인하세요. API 사용료는 ChatGPT 구독과 별도로 청구됩니다.

## 3. 서명자 정보 등록

자동 커밋과 DCO 서명에 사용할 권한이 있는 계정을 정합니다. **Variables → New repository variable**에서 다음 세 항목을 각각 추가합니다.

| 이름 | 입력할 값 |
| --- | --- |
| `SKILL_GIT_NAME` | 커밋과 `Signed-off-by`에 표시할 서명자 이름 |
| `SKILL_GIT_EMAIL` | 서명 계정의 [이메일 설정](https://github.com/settings/emails)에서 인증한 주소 |
| `SKILL_GITHUB_LOGIN` | 공개키를 등록할 GitHub 사용자명. 앞의 `@`은 제외합니다. |

## 4. 자동화 전용 SSH 서명 키 등록

신뢰할 수 있는 PC에서 Bash, OpenSSH, [GitHub CLI](https://cli.github.com/manual/gh_secret_set)를 사용합니다. `gh auth status`로 활성 계정에 저장소 Secret을 등록할 권한이 있는지 확인합니다. 기존 로그인 키나 배포 키는 재사용하지 마세요.

아래 명령은 임시 디렉터리에 암호 문구가 없는 전용 키를 만듭니다. 개인 키는 화면에 출력하지 않고 저장소 Secret으로 전달합니다. 공개키 한 줄을 복사할 수 있도록 출력한 뒤 임시 파일을 정리합니다. 다시 실행하면 기존 Secret이 교체되므로 공개키도 새로 등록해야 합니다.

```bash
(
  set -eu
  umask 077
  key_dir=$(mktemp -d)
  trap 'rm -f -- "$key_dir/signing" "$key_dir/signing.pub" && rmdir -- "$key_dir"' EXIT
  ssh-keygen -q -t ed25519 -N '' -C 'cyclo-ai-skill-refresh' -f "$key_dir/signing"
  gh secret set SKILL_SSH_SIGNING_KEY --repo ROBOTIS-GIT/cyclo_ai < "$key_dir/signing"
  cat "$key_dir/signing.pub"
)
```

1. `SKILL_GITHUB_LOGIN`에 지정한 계정으로 [SSH and GPG keys](https://github.com/settings/keys)를 엽니다.
2. **New SSH key**를 누르고 **Key type**에서 **Signing Key**를 선택합니다. 제목은 `cyclo-ai-skill-refresh`처럼 용도를 알아볼 수 있게 적습니다.
3. 출력된 `ssh-ed25519`로 시작하는 공개키 한 줄을 붙여 넣고 저장합니다. [GitHub의 SSH 키 등록 안내](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/adding-a-new-ssh-key-to-your-github-account)에서 키 유형을 확인할 수 있습니다.

개인 키와 API 키를 채팅, 이슈, PR 또는 저장소 파일에 붙여 넣지 마세요. 서명 키가 노출되면 GitHub 계정에서 해당 키를 삭제하고 새 키로 Secret과 공개키를 모두 교체하세요.

## 5. 첫 실행과 결과 확인

1. `main`에 병합한 뒤 [Actions → Check skill sources](https://github.com/ROBOTIS-GIT/cyclo_ai/actions/workflows/skill-source-check.yml)에서 **Run workflow**를 선택합니다.
2. 브랜치를 `main`으로 지정하고 **Save the report without running Codex or opening a PR**(`check_only`)을 선택해 실행합니다. **Artifacts → skill-source-report → skill-sources.json**에서 `counts`와 `affectedSkills`를 확인합니다. 이 실행은 API 키와 서명을 검증하지 않습니다.
3. 전체 실행은 같은 화면에서 `check_only`를 해제합니다. 이 옵션은 해당 수동 실행에만 적용됩니다. 예약 실행에서는 자동으로 전체 절차를 시도합니다.
4. 감시 경로에 변경이 있으면 `propose`, `review`, `publish` 순으로 진행됩니다. [열린 PR](https://github.com/ROBOTIS-GIT/cyclo_ai/pulls)에서 `feature-skill-refresh-*` 브랜치의 초안, 비교 링크와 커밋의 **Verified** 표시를 확인합니다. 로봇 제어 명령과 안전 조건은 병합 전에 직접 확인합니다.

| 증상 | 확인할 내용 |
| --- | --- |
| 성공했지만 PR이 없음 | `counts.changed`가 없거나 0이면 정상입니다. `check_only`, 실행 브랜치, 기존에 열린 자동 PR도 확인합니다. |
| `check` 실패 | 보고서에서 `unknown` 항목의 `error`를 확인합니다. 조회 실패를 해결한 뒤 다시 실행합니다. |
| `propose` 실패 | 두 Secret과 세 Variable의 이름, API 사용 권한, 과금 상태와 비교 자료 누락 여부를 확인합니다. |
| `review` 실패 | 테스트 로그와 생성된 `skill-proposal`, `skill-review` 아티팩트를 확인합니다. 자동 리뷰가 거절한 수정안은 수동으로 검토합니다. |
| `publish` 실패 | 공개키 유형과 등록 계정, 인증 이메일, 브랜치 쓰기 권한을 확인합니다. 실행 도중 `main`이 바뀌었다면 새로 실행합니다. 푸시 후 서명 검증에 실패하면 브랜치만 남을 수 있습니다. |

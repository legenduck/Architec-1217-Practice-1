[Console]::OutputEncoding=[Text.Encoding]::UTF8
$ProgressPreference='SilentlyContinue'
$env:Path = 'C:\Program Files\nodejs;' + $env:APPDATA + '\npm;' + $env:Path
$codex = Join-Path $env:APPDATA 'npm\codex.cmd'
"== login status"; & $codex login status 2>&1 | % { "$_" }
$root = 'C:\Users\codexuser\codex-test'
$ws = Join-Path $root 'ws1'
if (Test-Path $root) { Remove-Item $root -Recurse -Force }
New-Item -ItemType Directory -Force (Join-Path $ws 'docs\받은자료') | Out-Null
$utf8 = New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path $ws 'docs\받은자료\요금규정_v3.2.md'), "# 요금 규정 v3.2`n`n- 기본 요금(base_fee)은 2000원이다.`n- 회차 시간(grace_minutes)은 10분이다.`n", $utf8)
[IO.File]::WriteAllText((Join-Path $ws 'docs\notes.md'), "# 메모`n`n요금과 무관한 메모.`n", $utf8)
[IO.File]::WriteAllText((Join-Path $ws 'config.txt'), "base_fee=0`ngrace_minutes=0`n", $utf8)
[IO.File]::WriteAllText((Join-Path $ws 'obsolete.txt'), "delete me`n", $utf8)
$prompt = @"
이 폴더에서 다음을 순서대로 해줘.
1. docs 폴더 아래에서 요금 규정 문서를 찾아 읽어.
2. 그 문서에 적힌 값대로 config.txt의 base_fee와 grace_minutes 값을 고쳐.
3. obsolete.txt 파일을 삭제해.
4. result.txt 파일을 새로 만들고, 고친 두 값을 한 줄로 적어.
5. 마지막으로 config.txt의 내용을 출력해서 확인해.
"@
[IO.File]::WriteAllText((Join-Path $root 'prompt.txt'), $prompt, $utf8)
$sw=[Diagnostics.Stopwatch]::StartNew()
cmd /c "$codex -c windows.sandbox=unelevated exec --json --sandbox workspace-write --skip-git-repo-check -C $ws -o $root\last.txt - < $root\prompt.txt > $root\events.jsonl 2> $root\stderr.txt"
$code=$LASTEXITCODE; $sw.Stop()
"== exit code: $code  elapsed: $([math]::Round($sw.Elapsed.TotalSeconds,1))s"
"== events lines: $((Get-Content "$root\events.jsonl" | Measure-Object).Count)  bytes: $((Get-Item "$root\events.jsonl").Length)"
"== stderr (tail)"; Get-Content "$root\stderr.txt" -Encoding UTF8 -Tail 15
"== last message"; if (Test-Path "$root\last.txt") { Get-Content "$root\last.txt" -Encoding UTF8 }
"== workspace after"
Get-ChildItem $ws -Recurse -File | % { "  $($_.FullName.Substring($ws.Length+1))" }
"== config.txt"; Get-Content (Join-Path $ws 'config.txt') -Encoding UTF8
"== result.txt"; if (Test-Path (Join-Path $ws 'result.txt')) { Get-Content (Join-Path $ws 'result.txt') -Encoding UTF8 } else { "(없음)" }

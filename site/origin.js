// 어디서 넘어왔는지, 어느 실행을 보고 있었는지를 기억한다. 새로고침해도 남고, 창을 닫으면 지워진다.

const NAME = "practice1-origin";
let memory = { lastRun: {}, cameFrom: {} };
try {
  memory = { ...memory, ...JSON.parse(sessionStorage.getItem(NAME) || "{}") };
} catch {
  // 저장소를 쓸 수 없으면 이 화면에 있는 동안만 기억한다.
}

function keep() {
  try {
    sessionStorage.setItem(NAME, JSON.stringify(memory));
  } catch {
    // 위와 같다.
  }
}

/** 그 방식에서 마지막으로 본 실행. 메뉴로 다시 들어왔을 때 같은 실행을 보여 주는 데 쓴다. */
export const lastRun = (stage) => memory.lastRun[stage];
export function sawRun(stage, id) {
  memory.lastRun[stage] = id;
  keep();
}

/** 그 방식의 지침 화면에 어디서 들어왔는지(주소). "이전" 버튼이 이리로 돌아간다. */
export const cameFrom = (stage) => memory.cameFrom[stage];
export function enteredPrompt(stage, from) {
  memory.cameFrom[stage] = from;
  keep();
}

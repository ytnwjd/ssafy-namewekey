/**
 * 줄 단위 diff. 두 글의 가장 긴 공통 줄(LCS)을 남기고 나머지를 지운 줄 · 더한 줄로 표시한다.
 *
 * 결과: [{ type: 'same' | 'remove' | 'add', text, oldLine, newLine }]
 * oldLine · newLine은 1부터 세는 줄 번호 (없는 쪽은 null).
 */

// 줄 수의 곱이 이보다 크면 표를 만들지 않고 통째로 바뀐 것으로 본다 (본문 최대 20000자라 드묾)
const MAX_CELLS = 4_000_000

function splitLines(text) {
  return text ? text.split(/\r?\n/) : []
}

export function lineDiff(oldText, newText) {
  const before = splitLines(oldText ?? '')
  const after = splitLines(newText ?? '')

  // 앞뒤로 같은 줄은 표에서 빼서 계산을 줄인다
  let start = 0

  while (start < before.length && start < after.length && before[start] === after[start]) {
    start += 1
  }

  let endBefore = before.length
  let endAfter = after.length

  while (endBefore > start && endAfter > start && before[endBefore - 1] === after[endAfter - 1]) {
    endBefore -= 1
    endAfter -= 1
  }

  const result = []
  const same = (i, j) => ({ type: 'same', text: before[i], oldLine: i + 1, newLine: j + 1 })
  const remove = (i) => ({ type: 'remove', text: before[i], oldLine: i + 1, newLine: null })
  const add = (j) => ({ type: 'add', text: after[j], oldLine: null, newLine: j + 1 })

  for (let i = 0; i < start; i += 1) {
    result.push(same(i, i))
  }

  result.push(...middleDiff(before, after, start, endBefore, endAfter, { same, remove, add }))

  for (let k = 0; endBefore + k < before.length; k += 1) {
    result.push(same(endBefore + k, endAfter + k))
  }

  return result
}

function middleDiff(before, after, start, endBefore, endAfter, line) {
  const rows = endBefore - start
  const cols = endAfter - start
  const out = []

  if (rows * cols > MAX_CELLS) {
    for (let i = start; i < endBefore; i += 1) out.push(line.remove(i))
    for (let j = start; j < endAfter; j += 1) out.push(line.add(j))
    return out
  }

  // lcs[i][j] = before[start+i..] 와 after[start+j..] 의 공통 줄 수
  const lcs = Array.from({ length: rows + 1 }, () => new Uint32Array(cols + 1))

  for (let i = rows - 1; i >= 0; i -= 1) {
    for (let j = cols - 1; j >= 0; j -= 1) {
      lcs[i][j] =
        before[start + i] === after[start + j]
          ? lcs[i + 1][j + 1] + 1
          : Math.max(lcs[i + 1][j], lcs[i][j + 1])
    }
  }

  let i = 0
  let j = 0

  // 같은 자리에서 지운 줄을 더한 줄보다 먼저 보여 준다
  while (i < rows && j < cols) {
    if (before[start + i] === after[start + j]) {
      out.push(line.same(start + i, start + j))
      i += 1
      j += 1
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      out.push(line.remove(start + i))
      i += 1
    } else {
      out.push(line.add(start + j))
      j += 1
    }
  }

  for (; i < rows; i += 1) out.push(line.remove(start + i))
  for (; j < cols; j += 1) out.push(line.add(start + j))

  return out
}

/** 더한 줄 · 지운 줄 수. */
export function diffStats(lines) {
  return {
    added: lines.filter((line) => line.type === 'add').length,
    removed: lines.filter((line) => line.type === 'remove').length,
  }
}

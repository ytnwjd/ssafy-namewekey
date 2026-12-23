import { createRenderer } from 'vue'

const createNode = (tag, text = '') => ({
  tag,
  text,
  props: {},
  style: {},
  children: [],
  parent: null,
  // RouterView가 개발 모드에서 부른다
  getRootNode: () => null,
  // 입력창의 v-model이 부른다
  addEventListener: () => {},
})

function detach(node) {
  const siblings = node.parent?.children

  if (siblings) {
    siblings.splice(siblings.indexOf(node), 1)
    node.parent = null
  }
}

/** 화면을 단순한 객체 트리로 그리는 Vue 렌더러. DOM 없이 마운트 · 갱신 · 이벤트를 확인한다. */
const renderer = createRenderer({
  createElement: (tag) => createNode(tag),
  createText: (text) => createNode('#text', text),
  createComment: () => createNode('#comment'),
  setText: (node, text) => {
    node.text = text
  },
  setElementText: (node, text) => {
    node.children = [{ ...createNode('#text', text), parent: node }]
  },
  insert: (node, parent, anchor) => {
    detach(node)
    const index = anchor ? parent.children.indexOf(anchor) : parent.children.length
    parent.children.splice(index, 0, node)
    node.parent = parent
  },
  remove: detach,
  parentNode: (node) => node.parent,
  nextSibling: (node) => node.parent?.children[node.parent.children.indexOf(node) + 1] ?? null,
  patchProp: (node, key, _previous, next) => {
    node.props[key] = next
  },
})

export function textOf(node) {
  return node.text + node.children.map(textOf).join('')
}

export function findAll(node, match) {
  return [
    ...(match(node) ? [node] : []),
    ...node.children.flatMap((child) => findAll(child, match)),
  ]
}

/** 앱을 만들어 붙인다. setup(app)에서 라우터 같은 플러그인을 넣는다. */
export function mountPage(component, setup = () => {}) {
  const root = createNode('root')
  const app = renderer.createApp(component)

  setup(app)
  app.mount(root)

  return { root, unmount: () => app.unmount() }
}

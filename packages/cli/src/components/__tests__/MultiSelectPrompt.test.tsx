/** @jest-environment jsdom */
import { act, render } from '@testing-library/react'

type InputHandler = (input: string, key: Record<string, boolean>) => void
let handleInput: InputHandler = () => {}

jest.mock('ink', () => ({
  Box: ({ children }: React.PropsWithChildren) => <div>{children}</div>,
  Text: ({ children }: React.PropsWithChildren) => <span>{children}</span>,
  useInput: (handler: InputHandler) => {
    handleInput = handler
  },
}))

jest.mock('../FooterBar', () => ({ FooterBar: () => null }))
jest.mock('../KeyboardShortcutsOverlay', () => ({ KeyboardShortcutsOverlay: () => null }))

import { symbols } from '../../theme'
import { MultiSelectPrompt } from '../MultiSelectPrompt'

const items = Array.from({ length: 20 }, (_, i) => ({ label: `item-${i}`, value: i }))

describe('MultiSelectPrompt', () => {
  it('keeps the focused item on screen when the terminal shrinks', () => {
    const { container, rerender } = render(<MultiSelectPrompt items={items} onSubmit={jest.fn()} limit={18} />)
    for (let i = 0; i < 13; i++) act(() => handleInput('', { downArrow: true }))
    expect(container.textContent).toContain(symbols.bullet)

    rerender(<MultiSelectPrompt items={items} onSubmit={jest.fn()} limit={5} />)

    expect(container.textContent).toContain(symbols.bullet)
    expect(container.textContent).toContain('item-13')
    expect(container.textContent).not.toContain('item-8')
  })
})

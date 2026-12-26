export interface Method {
  book_id: string
  book_title: string
  reply: string
  question: string
  why: string
  alternatives: string[]
  scenario?: string
  opening?: string
  contact?: { is_renewal: boolean; next_action: string; next_contact: string }
}

export interface ReviewTurn {
  goal?: string
  round: number
  book_title: string
  parent: string
  original: string
  replacement: string
  advice: string
}

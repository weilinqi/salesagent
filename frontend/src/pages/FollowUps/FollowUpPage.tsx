import { Navigate, useLocation } from 'react-router-dom'

export default function FollowUpPage() {
  const { state } = useLocation()
  const source = state?.tableId && state?.rowId ? { tableId: state.tableId, rowId: state.rowId } : undefined
  return <Navigate replace to="/practice" state={{
    customerContext: { training_mode: 'follow_up' },
    userContext: { follow_up_source: source },
  }} />
}

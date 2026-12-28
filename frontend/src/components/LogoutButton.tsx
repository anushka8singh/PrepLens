import { useLogout } from '../hooks/useAuthActions'

export function LogoutButton() {
  const logout = useLogout()

  return (
    <>
      <button
        type="button"
        onClick={() => logout.mutate()}
        disabled={logout.isPending}
        className="min-h-11 cursor-pointer text-accent hover:underline disabled:opacity-60"
      >
        Log out
      </button>
      {logout.isError && (
        <p role="alert" className="w-full pb-2 text-right text-danger">
          You are still logged in. {logout.error.message}
        </p>
      )}
    </>
  )
}

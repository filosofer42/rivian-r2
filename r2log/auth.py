"""Signing in to Rivian from the setup page.

The password is passed straight to Rivian and never stored or logged. Only the
session Rivian hands back is saved, in .secrets/session.json.
"""

import asyncio
import time

from rivian import Rivian, exceptions as errors

import probe

CODE_LIFE = 600  # seconds to wait for the emailed or texted code


class SignInError(Exception):
    """Its message is shown to the person signing in."""


def explain(err: Exception) -> str:
    if isinstance(err, errors.RivianInvalidOTP):
        return "That code didn't work or has expired. Check it, or send a new one."
    if isinstance(err, errors.RivianTemporarilyLockedError):
        return "Rivian has locked this account for now after too many tries. Wait an hour, then try again."
    if isinstance(err, errors.RivianApiRateLimitError):
        return "Rivian is asking us to slow down. Wait 15 minutes, then try again."
    if isinstance(err, (errors.RivianInvalidCredentials, errors.RivianUnauthenticated,
                        errors.RivianBadRequestError)):
        return "Rivian didn't accept that email and password. Try them in the Rivian app if you're not sure."
    return "Couldn't reach Rivian's sign-in. Check your internet connection and try again."


class SignIn:
    """One sign-in at a time; `waiting` while it needs the code."""

    def __init__(self) -> None:
        self._client: Rivian | None = None
        self._email = ""
        self._since = 0.0
        self._lock = asyncio.Lock()

    @property
    def waiting(self) -> bool:
        return self._client is not None and time.monotonic() - self._since < CODE_LIFE

    async def close(self) -> None:
        client, self._client, self._email = self._client, None, ""
        if client:
            await client.close()

    async def start(self, email: str, password: str) -> bool:
        """True when signed in, False when a code is needed."""
        if self._lock.locked():
            raise SignInError("Still working on the last try.")
        async with self._lock:
            await self.close()
            client = self._client = Rivian(request_timeout=30)
            try:
                await client.create_csrf_token()
                await client.authenticate(email, password)
            except (errors.RivianApiException, OSError) as err:
                await self.close()
                raise SignInError(explain(err)) from None
            self._email, self._since = email, time.monotonic()
            return False if client.otp_needed else await self._done()

    async def finish(self, code: str) -> bool:
        async with self._lock:
            await self._check()
            try:
                await self._client.validate_otp(self._email, code)
            except (errors.RivianApiException, OSError) as err:
                raise SignInError(explain(err)) from None
            return await self._done()

    async def resend(self) -> None:
        async with self._lock:
            await self._check()
            try:
                await self._client.resend_otp()
            except (errors.RivianApiException, OSError):
                raise SignInError("Rivian didn't send a new code. Go back and sign in again.") from None

    async def _check(self) -> None:
        if not self.waiting:
            await self.close()
            raise SignInError("That sign-in timed out. Enter your email and password again.")

    async def _done(self) -> bool:
        probe.save_session(self._client)
        await self.close()
        return True

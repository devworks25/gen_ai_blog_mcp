# Okta sign-in

Writing tools act as the person who is signed in. The gateway uses the same Okta application as the blog, **GEN AI Blog**, so the blog API accepts its tokens without a change.

## Settings

1. In the Okta Admin Console, open **Applications and Resources > Applications > GEN AI Blog**. On the **General** tab, add this address to **Sign-in redirect URIs** and keep the others:

   ```
   http://localhost:8101/auth/callback
   ```

2. Copy `.env.example` to `.env`, and fill in `OKTA_ISSUER`, `OKTA_CLIENT_ID` and `OKTA_CLIENT_SECRET` with the values from `fastapi_blog/.env`. Keep the secret in `.env` only. `OKTA_CALLBACK_URL` is the address from step 1, and `OKTA_CALLBACK_PORT` its port.

3. Run `docker compose up -d` in the gateway's folder, so that it reads the new values.

The values are given to the container when it starts. They are never part of the Docker image.

## What happens when you sign in

1. You ask your AI app to write something. If nobody is signed in, it shows you a link to Okta. Open it and sign in.
2. Okta sends the browser back to the address above with a one-time code. The gateway listens there only during a sign-in, for at most 5 minutes, and Docker lets only this computer in.
3. The gateway trades the code for an access token, and the browser says that you are signed in.
4. Go back to the AI app and ask again. The gateway sends the token to the blog API with every writing call, and the API checks it as usual.

The website's chat doesn't use this sign-in. It sends the token from the website's own login.

The token lasts one hour and is kept only in memory. Quit the AI app to sign out of the gateway. The browser can stay signed in to Okta, so use Okta's own sign-out page to switch to another person.

## Who can sign in

Members of `BlogUsers` and `BlogAdmins`. Everyone has the rights of a normal blog user here, moderators too, so new posts and comments wait for approval. People who are only in `BlogAgents` can't sign in to the gateway yet.

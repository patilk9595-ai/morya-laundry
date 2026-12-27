# Morya Laundrylux booking and pickup

## Run on your computer
1. `pip install -r requirements.txt`
2. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and set your own password.
3. `streamlit run app.py`

## Upload to GitHub
Create a new repository, choose **Add file > Upload files**, and upload app.py, db.py, banner.jpg, requirements.txt, README.md and .gitignore.
Never upload `secrets.toml`.

## Put it online
1. Go to share.streamlit.io, sign in with GitHub and create an app from the repository (main file: `app.py`).
2. In Advanced settings > Secrets, add `ADMIN_PASSWORD` and `DATABASE_URL`.
3. Get `DATABASE_URL` from a hosted PostgreSQL service such as Supabase or Neon. Without it, orders and rates are stored in a local file that Streamlit Cloud can erase.
4. Open Admin > Shop and QR, set the address, map location and public app link, then download the QR code.

## Limits
- WhatsApp messages are sent when someone taps the button, not automatically.
- There is no OTP check of customer mobile numbers.

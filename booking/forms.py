import re

from django import forms


class BookingForm(forms.Form):
    customer_name = forms.CharField(label="Your name", max_length=120)
    customer_phone = forms.CharField(label="Mobile number", max_length=30,
                                     help_text="We'll text your confirmation and a reminder.")
    customer_email = forms.EmailField(label="Email (optional)", required=False)
    notes = forms.CharField(label="Anything we should know? (optional)", required=False,
                            max_length=500, widget=forms.Textarea(attrs={"rows": 2}))
    # Hidden field real people never fill in; spam bots usually do.
    website = forms.CharField(required=False, widget=forms.HiddenInput)

    def clean_customer_phone(self):
        phone = self.cleaned_data["customer_phone"].strip()
        digits = re.sub(r"\D", "", phone)
        if not re.fullmatch(r"\+?[\d\s\-()]+", phone) or not 7 <= len(digits) <= 15:
            raise forms.ValidationError("Enter a valid phone number, e.g. 0300 1234567.")
        return phone

    def clean_website(self):
        if self.cleaned_data["website"]:
            raise forms.ValidationError("Spam check failed.")
        return ""

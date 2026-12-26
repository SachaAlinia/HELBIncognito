# Valide les informations d’inscription et les modifications du compte et du profil.
from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Profile


class UserRegisterForm(UserCreationForm):
    # UserCreationForm compare les deux mots de passe. Ici, on exige aussi une adresse e-mail.
    email = forms.EmailField()

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2']


class UserUpdateForm(forms.ModelForm):
    email = forms.EmailField()

    class Meta:
        model = User
        fields = ['username', 'email']


class ProfileUpdateForm(forms.ModelForm):
    # L'avatar est enregistré dans Profile, les identifiants dans User.
    class Meta:
        model = Profile
        fields = ['image']

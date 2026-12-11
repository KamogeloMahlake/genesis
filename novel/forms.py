from django import forms
from django.contrib.auth.forms import UserChangeForm

from .models import Genre, User


class EditProfileForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = [
            "username",
            "email",
            "gender",
            "location",
            "date_of_birth",
            "about",
            "user_image",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for _, field in self.fields.items():
            field.widget.attrs["class"] = "form-control"


class NewNovelForm(forms.Form):
    novel_image = forms.ImageField(
        label="Image",
        help_text="",
        widget=forms.FileInput(attrs={"class": "form-control"}),
        required=False,
    )
    title = forms.CharField(
        label="Title (Required)",
        widget=forms.TextInput(attrs={"class": "form-control"}),
        max_length=200,
    )
    description = forms.CharField(
        label="Description (Required)",
        widget=forms.Textarea(attrs={"class": "form-control"}),
    )
    genres = forms.MultipleChoiceField(
        choices=[genre.serialize() for genre in Genre.objects.all()],
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, novel=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.novel = novel  

    def clean_title(self):
        from .models import Novel

        title = self.cleaned_data["title"].strip()
        taken = Novel.objects.filter(title__iexact=title)
        if self.novel is not None:
            taken = taken.exclude(pk=self.novel.pk)
        if taken.exists():
            raise forms.ValidationError("A novel with this title already exists.")
        return title


class NewChapterForm(forms.Form):
    num = forms.IntegerField(
        label="Chapter Number (Required)",
        min_value=0,
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    title = forms.CharField(
        label="Title (Required)",
        widget=forms.TextInput(attrs={"class": "form-control"}),
        max_length=200,
    )
    content = forms.CharField(
        label="Chapter Content (Required)",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 50}),
    )
    is_draft = forms.BooleanField(
        label="Save as draft (hidden from readers)",
        required=False,
        widget=forms.CheckboxInput(),
    )
    publish_at = forms.DateTimeField(
        label="Release at (UTC, optional)",
        required=False,
        input_formats=[
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
        ],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local", "class": "form-control"},
            format="%Y-%m-%dT%H:%M",
        ),
        help_text="Leave empty to publish now. A future time hides the chapter until then.",
    )

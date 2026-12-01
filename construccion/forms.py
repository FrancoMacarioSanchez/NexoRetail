from django import forms

from .models import Mezcla

INPUT = ('w-full px-2 py-1.5 bg-gray-50 dark:bg-gray-900 border border-gray-200 '
         'dark:border-gray-700 rounded-lg text-gray-800 dark:text-white outline-none '
         'focus:ring-2 focus:ring-accent text-sm')


class MezclaForm(forms.ModelForm):
    class Meta:
        model = Mezcla
        fields = ['nombre', 'uso', 'descripcion', 'cemento_kg_m3', 'cal_kg_m3',
                  'arena_m3_m3', 'piedra_m3_m3', 'activo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name != 'activo':
                field.widget.attrs['class'] = INPUT

    def has_changed(self):
        # La fila extra (nueva mezcla) se ignora si no se escribió un nombre.
        if not self.instance.pk and not (self.data.get(self.add_prefix('nombre')) or '').strip():
            return False
        return super().has_changed()

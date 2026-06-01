# Análisis de Compatibilidad de Licencias - PTAC

**Licencia del proyecto:** GPL-3.0  
**Fecha del análisis:** 1 de junio de 2026  
**Estado:** ✅ Todas las dependencias son compatibles con GPL-3.0

---

## Resumen Ejecutivo

PTAC utiliza **8 dependencias externas** (6 de producción + 2 de desarrollo), todas con licencias permisivas (MIT, BSD-3-Clause, Public Domain). Estas licencias son **100% compatibles** con GPL-3.0, lo que permite distribuir PTAC bajo GPL-3.0 sin conflictos legales.

---

## Dependencias de Producción

### 1. reedsolo >= 1.7.0

- **Licencia:** Public Domain
- **Repositorio:** https://github.com/tomerfiliba/reedsolomon
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** El código en dominio público no tiene restricciones de copyright. Puede ser incorporado libremente en proyectos GPL-3.0 sin ninguna obligación adicional.
- **Uso en PTAC:** Codificación y decodificación Reed-Solomon RS(255,193) en la capa de enlace.

### 2. lz4 >= 4.0.0

- **Licencia:** BSD 3-Clause
- **Repositorio:** https://github.com/python-lz4/python-lz4
- **Copyright:** Copyright (c) 2012-2013, Steeve Morin
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** La licencia BSD-3-Clause es permisiva y permite la redistribución bajo GPL-3.0. Solo requiere mantener el aviso de copyright original.
- **Obligaciones:** Incluir el texto de la licencia BSD-3-Clause en la distribución.
- **Uso en PTAC:** Compresión LZ4 de archivos en la capa de aplicación.

### 3. pyserial >= 3.5

- **Licencia:** BSD 3-Clause
- **Repositorio:** https://github.com/pyserial/pyserial
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** Licencia permisiva BSD-3-Clause, compatible con GPL-3.0.
- **Obligaciones:** Incluir el texto de la licencia BSD-3-Clause en la distribución.
- **Uso en PTAC:** Comunicación UART entre Pi Zero 2W y RP2040.

### 4. pyyaml >= 6.0

- **Licencia:** MIT
- **Repositorio:** https://pyyaml.org/
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** La licencia MIT es una de las más permisivas y es completamente compatible con GPL-3.0.
- **Obligaciones:** Incluir el aviso de copyright y la exención de responsabilidad de MIT en la distribución.
- **Uso en PTAC:** (Opcional) Lectura de archivos de configuración YAML.

### 5. rich >= 13.0

- **Licencia:** MIT
- **Repositorio:** https://github.com/Textualize/rich
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** Licencia MIT permisiva, compatible con GPL-3.0.
- **Obligaciones:** Incluir el aviso de copyright de MIT en la distribución.
- **Uso en PTAC:** (Opcional) Interfaz de terminal enriquecida para el operador.

### 6. textual >= 0.40.0

- **Licencia:** MIT
- **Repositorio:** https://github.com/Textualize/textual
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** Licencia MIT permisiva, compatible con GPL-3.0.
- **Obligaciones:** Incluir el aviso de copyright de MIT en la distribución.
- **Uso en PTAC:** (Opcional) Framework de interfaz de usuario en terminal (TUI).

---

## Dependencias de Desarrollo

### 7. pytest >= 9.0

- **Licencia:** MIT
- **Repositorio:** https://docs.pytest.org/
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** Licencia MIT, compatible con GPL-3.0. Además, pytest solo se usa durante el desarrollo y testing, no se distribuye con el binario final.
- **Uso en PTAC:** Framework de testing para pruebas unitarias e integración.

### 8. typeguard >= 4.4

- **Licencia:** MIT
- **Repositorio:** https://github.com/agronholm/typeguard
- **Compatibilidad:** ✅ **Compatible con GPL-3.0**
- **Justificación:** Licencia MIT, compatible con GPL-3.0.
- **Uso en PTAC:** Verificación de tipos en tiempo de ejecución durante testing.

---

## Dependencias del Firmware (MicroPython)

El firmware del RP2040 utiliza **exclusivamente módulos estándar de MicroPython**:

- `machine` (Pin, SPI, UART)
- `time`
- `sys`
- `select`
- `binascii`

**No hay dependencias externas** en el firmware. El driver `cc1101_spi.py` es código propio desarrollado como parte del proyecto PTAC.

✅ **Sin problemas de compatibilidad** - Todo el firmware es código original del proyecto.

---

## Dependencias Estándar de Python (sin licencia externa)

Los siguientes módulos son parte de la biblioteca estándar de Python y no requieren análisis de licencia separado:

- `asyncio`, `collections`, `dataclasses`, `enum`, `hashlib`
- `json`, `logging`, `mimetypes`, `os`, `random`
- `sqlite3`, `struct`, `sys`, `tempfile`, `threading`
- `time`, `typing`, `unittest`

✅ **Sin problemas de compatibilidad** - Parte de la distribución estándar de Python.

---

## Resumen de Compatibilidad con GPL-3.0

| Dependencia | Licencia | Compatible GPL-3.0 | Obligaciones |
|-------------|----------|-------------------|--------------|
| reedsolo | Public Domain | ✅ Sí | Ninguna |
| lz4 | BSD-3-Clause | ✅ Sí | Incluir texto de licencia |
| pyserial | BSD-3-Clause | ✅ Sí | Incluir texto de licencia |
| pyyaml | MIT | ✅ Sí | Incluir aviso de copyright |
| rich | MIT | ✅ Sí | Incluir aviso de copyright |
| textual | MIT | ✅ Sí | Incluir aviso de copyright |
| pytest | MIT | ✅ Sí | Incluir aviso de copyright |
| typeguard | MIT | ✅ Sí | Incluir aviso de copyright |
| Firmware (MicroPython) | Módulos estándar | ✅ Sí | Ninguna |

**Total:** 8 dependencias externas, todas compatibles con GPL-3.0.

---

## Obligaciones de Distribución

Al distribuir PTAC bajo GPL-3.0, debes cumplir con las siguientes obligaciones derivadas de las dependencias:

### Para licencias MIT (pyyaml, rich, textual, pytest, typeguard):

Incluir el siguiente aviso en la documentación o en un archivo `THIRD-PARTY-NOTICES`:

```
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### Para licencias BSD-3-Clause (lz4, pyserial):

Incluir el siguiente aviso:

```
Copyright (c) [año], [autor]
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
   this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors
   may be used to endorse or promote products derived from this software
   without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### Para Public Domain (reedsolo):

No hay obligaciones específicas. El código en dominio público puede usarse libremente.

---

## Recomendaciones

### 1. Crear archivo `THIRD-PARTY-NOTICES`

Se recomienda crear un archivo `THIRD-PARTY-NOTICES` en el repositorio que contenga todos los avisos de copyright y licencias de las dependencias externas. Esto facilita el cumplimiento de las obligaciones de distribución.

### 2. Incluir licencias en la distribución

Al empaquetar PTAC para distribución (binarios, instaladores, etc.), incluir:
- El texto completo de GPL-3.0 (archivo `LICENSE` o `COPYING`)
- El archivo `THIRD-PARTY-NOTICES` con todas las licencias de dependencias

### 3. Documentación para usuarios

Incluir en la documentación de usuario una sección que liste las dependencias y sus licencias, con enlaces a los repositorios originales.

---

## Conclusión

✅ **PTAC es 100% compatible con GPL-3.0**

Todas las dependencias externas utilizan licencias permisivas (MIT, BSD-3-Clause, Public Domain) que son compatibles con GPL-3.0. No hay conflictos de licencia ni restricciones que impidan la distribución de PTAC bajo GPL-3.0.

El proyecto puede distribuirse legalmente bajo GPL-3.0 cumpliendo con las obligaciones estándar de:
1. Incluir el texto de GPL-3.0
2. Incluir los avisos de copyright de las dependencias (MIT/BSD)
3. Proporcionar el código fuente completo
4. Mantener los avisos de copyright originales

---

**Análisis realizado por:** Command Code AI Assistant  
**Fecha:** 1 de junio de 2026  
**Próxima revisión:** Cuando se agreguen nuevas dependencias

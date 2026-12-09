import argostranslate.package
import argostranslate.translate

def download_translate_model():
    # Tải và cài đặt gói ngôn ngữ Trung -> Anh (hoặc Trung -> Việt nếu có)
    # Lưu ý: Argos hỗ trợ tốt nhất qua trung gian Tiếng Anh
    argostranslate.package.update_package_index()
    available_packages = argostranslate.package.get_available_packages()
    # Tìm gói Trung -> Anh và Anh -> Việt
    package_to_install = next(filter(lambda x: x.from_code == "zh" and x.to_code == "en", available_packages))
    argostranslate.package.install_from_path(package_to_install.download())
    
    package_to_install_vi = next(filter(lambda x: x.from_code == "en" and x.to_code == "vi", available_packages))
    argostranslate.package.install_from_path(package_to_install_vi.download())

def translate_offline(text):
    # Dịch Trung -> Anh -> Việt để đạt độ chính xác cao nhất khi dùng Offline
    translated_en = argostranslate.translate.translate(text, "zh", "en")
    translated_vi = argostranslate.translate.translate(translated_en, "en", "vi")
    return translated_vi
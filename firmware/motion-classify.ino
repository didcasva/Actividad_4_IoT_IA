#include <class-mov-mpu6050_inferencing.h>


// Envio de datos de acelerómetro por comunicación serial hacia el
// data forwarder de Edge Impulse

/*
    Ejemplo de inferencia para datos de acelerómetro MPU6050 + ESP32
*/

/* Librerías ---------------------------------------------------------------- */

#include <Adafruit_MPU6050.h>  // Click aquí para descargar librería: http://librarymanager/All#Adafruit_MPU6050
#include <Adafruit_Sensor.h>  // Click aquí para descargar librería: https://github.com/adafruit/Adafruit_Sensor
#include <Wire.h>

/* Constantes -------------------------------------------------------- */

#define MAX_ACCEPTED_RANGE  2.0f        // starting 03/2022, models are generated setting range to +-2, but this example use Arudino library which set range to +-4g. If you are using an older model, ignore this value and use 4.0f instead


Adafruit_MPU6050 mpu;

/* Variables privadas ------------------------------------------------------- */
static bool debug_nn = false; // Poner en "true" si quieres ver las caracteristicas detalladas de los datos

/**
  @brief      Arduino setup
*/
void setup()
{

  Serial.begin(115200);
  while (!Serial)
    delay(10); // pausa hasta que el puerto serial inicie

  Serial.println("Analizador de Movimiento");

  if (!mpu.begin()) {
    ei_printf("Error iniciando MPU6050!\r\n");
  }
  else {
    ei_printf("MPU6050 encontrado\r\n");
  }

  mpu.setAccelerometerRange(MPU6050_RANGE_2_G);
  mpu.setFilterBandwidth(MPU6050_BAND_94_HZ);

  if (EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME != 3) {
    ei_printf("ERR: EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME debe ser igual a 3 (los ejes del sensor)\n");
    return;
  }
}

/**
   @brief Devuelve el signo del número

   @param number
   @return entero 1 si es positivo(o 0) -1 si es negativo
*/
float ei_get_sign(float number) {
  return (number >= 0.0) ? 1.0 : -1.0;
}

/**
  @brief      Lee el sensor y corre la inferencia

  @param[in]  si debug es 1 imprime los datos detallados
*/
void loop()
{
  ei_printf("\nComenzando inferencia en 2 segundos...\n");

  delay(2000);

  ei_printf("Sampleando...\n");

  // Allocate a buffer here for the values we'll read from the IMU
  float buffer[EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE] = { 0 };

  for (size_t ix = 0; ix < EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE; ix += 3) {
    // Determine the next tick (and then sleep later)
    uint64_t next_tick = micros() + (EI_CLASSIFIER_INTERVAL_MS * 1000);

    /* Recolectar datos nuevos del sensor */
    sensors_event_t a, g, temp;
    mpu.getEvent(&a, &g, &temp);

    buffer[ix] = a.acceleration.x;
    buffer[ix + 1] = a.acceleration.y;
    buffer[ix + 2] = a.acceleration.z;

    delayMicroseconds(next_tick - micros());
  }

  // Turn the raw buffer in a signal which we can the classify
  signal_t signal;
  int err = numpy::signal_from_buffer(buffer, EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE, &signal);
  if (err != 0) {
    ei_printf("Failed to create signal from buffer (%d)\n", err);
    return;
  }

  // Run the classifier
  ei_impulse_result_t result = { 0 };

  err = run_classifier(&signal, &result, debug_nn);
  if (err != EI_IMPULSE_OK) {
    ei_printf("ERR: Failed to run classifier (%d)\n", err);
    return;
  }

  // print the predictions
  ei_printf("Predictions ");
  ei_printf("(DSP: %d ms., Classification: %d ms., Anomaly: %d ms.)",
            result.timing.dsp, result.timing.classification, result.timing.anomaly);
  ei_printf(": \n");
  for (size_t ix = 0; ix < EI_CLASSIFIER_LABEL_COUNT; ix++) {
    ei_printf("    %s: %.5f\n", result.classification[ix].label, result.classification[ix].value);
  }


}
